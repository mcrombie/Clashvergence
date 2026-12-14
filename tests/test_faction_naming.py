"""Plain language:
    Protect the behavior of faction identity.

Technical role:
    Exercise naming rules, culture roots and identity consistency through regression
    cases.
"""

import json
import os
import sys
import types
import unittest
from unittest.mock import patch

from src.factions.faction_naming import (
    REAL_NAME_BLOCKLIST,
    extract_culture_root,
    generate_faction_identities,
    get_culture_name_signature,
)
from src.factions.creation import create_factions
from src.geography.maps import MAPS
from src.core.models import FactionIdentity
from src.factions.polity_naming import culture_roots_for_names
from src.core.simulation import run_simulation
from src.core.world import create_world
from src.persistence.world_serialization import deserialize_world, serialize_world


def _build_test_language_overrides():
    return {
        "Faction1": {
            "family_name": "Mittoli",
            "traditions": ["azhoran", "mittoli"],
            "inspirations": ["Azhora", "Mittolo", "Caeras"],
            "candidate_pool": ["Caeloss", "Velith"],
            "onsets": ["cael", "vel", "gal"],
            "middles": ["a", "e", "o"],
            "suffixes": ["oss", "ith", "om"],
            "seed_fragments": ["azh", "cael", "gal", "mitt", "vel"],
            "lexical_roots": {
                "settlement": ["hom", "mitt"],
                "river": ["cael", "nil"],
                "dynasty": ["azh", "dael"],
            },
            "style_notes": ["Azhoran Mittoli test profile."],
            "shift_keys": [],
        }
    }


class _FakeResponse:
    def __init__(self, output_text):
        self.output_text = output_text


class _FakeResponsesAPI:
    def __init__(self, output_text):
        if isinstance(output_text, list):
            self._output_texts = list(output_text)
        else:
            self._output_texts = [output_text]

    def create(self, **kwargs):
        if len(self._output_texts) > 1:
            return _FakeResponse(self._output_texts.pop(0))
        return _FakeResponse(self._output_texts[0])


class _FakeOpenAIClient:
    def __init__(self, output_text):
        self.responses = _FakeResponsesAPI(output_text)


class FactionNamingTests(unittest.TestCase):
    def test_culture_root_strips_directional_and_government_tokens(self):
        cases = {
            "East Lond Kingdom": "lond",
            "Greater Grassic Council Realm": "grassic",
            "Old Grassic Kin Tribe": "grassic kin",
            "South-Western Lond Republic": "lond",
        }

        for name, expected_root in cases.items():
            with self.subTest(name=name):
                self.assertEqual(extract_culture_root(name), expected_root)

    def test_culture_name_signature_preserves_qualifiers(self):
        cases = {
            "East Lond Kingdom": "east lond",
            "Greater Grassic Council Realm": "greater grassic",
            "Old Grassic Kin Tribe": "old grassic kin",
            "South-Western Lond Republic": "south western lond",
        }

        for name, expected_signature in cases.items():
            with self.subTest(name=name):
                self.assertEqual(get_culture_name_signature(name), expected_signature)

    def test_world_creation_initializes_active_culture_roots(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="culture-root-registry",
        )
        active_faction_names = {
            region.owner
            for region in world.regions.values()
            if region.owner in world.factions
        }
        expected_roots = culture_roots_for_names(
            world.factions[name].culture_name
            for name in active_faction_names
        )

        self.assertIsInstance(world.culture_roots, set)
        self.assertTrue(world.culture_roots)
        self.assertEqual(world.culture_roots, expected_roots)

    def test_culture_roots_serialize_as_json_safe_list_and_restore_as_set(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="culture-root-round-trip",
        )

        payload = serialize_world(world)
        json.dumps(payload)
        restored = deserialize_world(payload)

        self.assertIsInstance(payload["culture_roots"], list)
        self.assertEqual(payload["culture_roots"], sorted(world.culture_roots))
        self.assertIsInstance(restored.culture_roots, set)
        self.assertEqual(restored.culture_roots, world.culture_roots)

    def test_legacy_save_without_culture_roots_rebuilds_registry(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="legacy-culture-root-save",
        )
        payload = serialize_world(world)
        payload.pop("culture_roots")

        restored = deserialize_world(payload)
        active_faction_names = {
            region.owner
            for region in restored.regions.values()
            if region.owner in restored.factions
        }
        expected_roots = culture_roots_for_names(
            restored.factions[name].culture_name
            for name in active_faction_names
        )

        self.assertIsInstance(restored.culture_roots, set)
        self.assertTrue(restored.culture_roots)
        self.assertEqual(restored.culture_roots, expected_roots)

    def test_generation_is_deterministic_for_same_seed(self):
        first = [identity.display_name for identity in generate_faction_identities(4, naming_seed="multi_ring_symmetry")]
        second = [identity.display_name for identity in generate_faction_identities(4, naming_seed="multi_ring_symmetry")]
        self.assertEqual(first, second)

    def test_generation_varies_by_seed_and_remains_unique(self):
        first = generate_faction_identities(6, naming_seed="multi_ring_symmetry")
        second = generate_faction_identities(6, naming_seed="thirty_seven_region_ring")

        first_names = [identity.display_name for identity in first]
        second_names = [identity.display_name for identity in second]

        self.assertEqual(len(first_names), len(set(first_names)))
        self.assertEqual(len(second_names), len(set(second_names)))
        self.assertNotEqual(first_names, second_names)

    def test_world_creation_is_deterministic_for_same_explicit_seed(self):
        first = create_world(map_name="thirteen_region_ring", num_factions=4, seed="repeatable-seed")
        second = create_world(map_name="thirteen_region_ring", num_factions=4, seed="repeatable-seed")

        self.assertEqual(list(first.factions), list(second.factions))
        first_region_names = {name: region.display_name for name, region in first.regions.items()}
        second_region_names = {name: region.display_name for name, region in second.regions.items()}
        self.assertEqual(first_region_names, second_region_names)

    def test_world_creation_varies_for_different_explicit_seeds(self):
        first = create_world(map_name="thirteen_region_ring", num_factions=4, seed="seed-a")
        second = create_world(map_name="thirteen_region_ring", num_factions=4, seed="seed-b")

        self.assertNotEqual(list(first.factions), list(second.factions))

    def test_generated_schema_contains_future_facing_identity_fields(self):
        identities = generate_faction_identities(4, naming_seed="thirteen_region_ring")

        for index, identity in enumerate(identities, start=1):
            self.assertEqual(identity.internal_id, f"Faction{index}")
            self.assertTrue(identity.culture_name)
            self.assertTrue(identity.language_profile.family_name)
            self.assertEqual(identity.polity_tier, "band")
            self.assertEqual(identity.government_form, "leader")
            self.assertEqual(identity.government_type, "Band")
            self.assertEqual(identity.display_name, f"{identity.culture_name} Band")
            self.assertTrue(identity.source_traditions)
            self.assertIn(identity.generation_method, {"curated_source_fusion", "ai_fused_sources"})
            self.assertTrue(identity.candidate_pool)
            self.assertIn("settlement", identity.language_profile.lexical_roots)
            self.assertTrue(identity.language_profile.lexical_roots["settlement"])
            self.assertIn("dynasty", identity.language_profile.lexical_roots)

    def test_world_specific_proto_language_families_are_shared_across_some_factions(self):
        identities = generate_faction_identities(6, naming_seed="proto_family_case")

        family_names = [identity.language_profile.family_name for identity in identities]
        unique_families = set(family_names)

        self.assertGreater(len(unique_families), 1)
        self.assertLess(len(unique_families), len(identities))
        for identity in identities:
            self.assertIn(identity.language_profile.family_name, family_names)
            self.assertTrue(identity.language_profile.onsets)
            self.assertTrue(identity.language_profile.suffixes)
            self.assertTrue(identity.language_profile.lexical_roots)

    def test_world_specific_proto_language_families_vary_by_seed(self):
        first = generate_faction_identities(6, naming_seed="proto_family_seed_a")
        second = generate_faction_identities(6, naming_seed="proto_family_seed_b")

        first_families = [identity.language_profile.family_name for identity in first]
        second_families = [identity.language_profile.family_name for identity in second]

        self.assertNotEqual(first_families, second_families)

    def test_language_family_overrides_seed_specific_factions(self):
        identities = generate_faction_identities(
            2,
            naming_seed="override_case",
            language_family_overrides=_build_test_language_overrides(),
        )

        self.assertEqual(identities[0].internal_id, "Faction1")
        self.assertEqual(identities[0].language_profile.family_name, "Mittoli")
        self.assertIn("mittoli", identities[0].source_traditions)
        self.assertIn("hom", identities[0].language_profile.lexical_roots["settlement"])
        self.assertIn("cael", identities[0].language_profile.lexical_roots["river"])
        self.assertNotEqual(identities[1].language_profile.family_name, "Mittoli")

    def test_language_family_overrides_can_pin_faction_culture_names(self):
        overrides = {
            "Faction1": {
                **_build_test_language_overrides()["Faction1"],
                "family_name": "Boueni",
                "default_culture_name": "Boueni",
                "traditions": ["azhoran", "boueni"],
            }
        }

        identity = generate_faction_identities(
            1,
            naming_seed="standard_azhora_case",
            language_family_overrides=overrides,
        )[0]

        self.assertEqual(identity.culture_name, "Boueni")
        self.assertEqual(identity.display_name, "Boueni Band")
        self.assertEqual(identity.language_profile.family_name, "Boueni")
        self.assertEqual(identity.generation_method, "map_language_family_override")
        self.assertFalse(identity.ai_generated)

    def test_duplicate_pinned_culture_names_fall_back_without_overwriting_factions(self):
        family = {
            **_build_test_language_overrides()["Faction1"],
            "default_culture_name": "Lond",
            "default_display_name": "Lond Band",
        }
        identities = generate_faction_identities(
            2,
            naming_seed="duplicate-pinned-cultures",
            language_family_overrides={
                "Faction1": family,
                "Faction2": family,
            },
        )

        self.assertEqual(identities[0].culture_name, "Lond")
        self.assertNotEqual(identities[1].culture_name, "Lond")
        self.assertEqual(len({identity.culture_name for identity in identities}), 2)
        self.assertEqual(len({identity.display_name for identity in identities}), 2)
        self.assertEqual(
            identities[1].generation_method,
            "map_language_family_collision_fallback",
        )
        factions = create_factions(
            2,
            naming_seed="duplicate-pinned-cultures",
            language_family_overrides={
                "Faction1": family,
                "Faction2": family,
            },
        )
        self.assertEqual(len(factions), 2)

    def test_duplicate_pinned_display_names_do_not_overwrite_factions(self):
        base_family = _build_test_language_overrides()["Faction1"]
        factions = create_factions(
            2,
            naming_seed="duplicate-pinned-displays",
            language_family_overrides={
                "Faction1": {
                    **base_family,
                    "default_culture_name": "Alori",
                    "default_display_name": "The Realm",
                },
                "Faction2": {
                    **base_family,
                    "default_culture_name": "Belori",
                    "default_display_name": "The Realm",
                },
            },
        )

        self.assertEqual(len(factions), 2)
        self.assertEqual(len({faction.display_name for faction in factions.values()}), 2)

    def test_duplicate_pinned_name_fallback_handles_short_family_fragments(self):
        short_family = {
            "family_name": "A",
            "default_culture_name": "Lond",
            "traditions": ["custom"],
            "inspirations": ["A"],
            "candidate_pool": ["A"],
            "onsets": ["a"],
            "middles": ["a"],
            "suffixes": ["a"],
            "seed_fragments": ["a"],
            "lexical_roots": {},
        }

        identities = generate_faction_identities(
            2,
            naming_seed="short-duplicate-pinned-cultures",
            language_family_overrides={
                "Faction1": short_family,
                "Faction2": short_family,
            },
        )

        self.assertEqual(len({identity.display_name for identity in identities}), 2)

    def test_world_creation_uses_map_language_family_overrides(self):
        map_name = "language_override_test_map"
        MAPS[map_name] = {
            "description": "test map with explicit language family overrides",
            "num_factions": 1,
            "faction_language_families": _build_test_language_overrides(),
            "regions": {
                "Homeland": {
                    "neighbors": [],
                    "owner": "Faction1",
                    "resources": 2,
                    "terrain_tags": ["plains"],
                    "climate": "temperate",
                }
            },
        }
        try:
            world = create_world(map_name=map_name, num_factions=1, seed="override-world")
        finally:
            MAPS.pop(map_name, None)

        faction = next(iter(world.factions.values()))
        ethnicity = world.ethnicities[faction.primary_ethnicity]
        self.assertEqual(faction.identity.language_profile.family_name, "Mittoli")
        self.assertEqual(ethnicity.language_profile.family_name, "Mittoli")
        self.assertIn("hom", ethnicity.language_profile.lexical_roots["settlement"])

    def test_legacy_government_labels_infer_structure(self):
        identity = FactionIdentity(
            internal_id="FactionX",
            culture_name="Valeri",
            government_type="Kingdom",
        )

        self.assertEqual(identity.polity_tier, "state")
        self.assertEqual(identity.government_form, "monarchy")
        self.assertEqual(identity.display_name, "Valeri Kingdom")

    def test_legacy_generic_state_label_resolves_to_specific_official_name(self):
        identity = FactionIdentity(
            internal_id="FactionX",
            culture_name="Valeri",
            government_type="State",
            display_name="Valeri State",
        )

        self.assertEqual(identity.polity_tier, "state")
        self.assertEqual(identity.government_form, "council")
        self.assertEqual(identity.government_type, "Council Realm")
        self.assertEqual(identity.display_name, "Valeri Council Realm")
        self.assertNotIn(" State", identity.display_name)

    def test_generated_culture_names_do_not_copy_blocked_historical_names(self):
        identities = generate_faction_identities(12, naming_seed="historical_guardrails")
        normalized_blocklist = {name.lower() for name in REAL_NAME_BLOCKLIST}

        for identity in identities:
            self.assertNotIn(identity.culture_name.lower(), normalized_blocklist)

    def test_world_translates_internal_map_owners_to_generated_names(self):
        world = create_world(map_name="thirty_seven_region_ring", num_factions=4)

        faction_names = set(world.factions)
        self.assertTrue(faction_names)

        for region in world.regions.values():
            if region.owner is None:
                continue
            self.assertIn(region.owner, faction_names)
            self.assertFalse(region.owner.startswith("Faction"))

    def test_simulation_events_keep_generated_faction_names(self):
        world = create_world(map_name="multi_ring_symmetry", num_factions=4)
        world = run_simulation(world, num_turns=4, verbose=False)

        self.assertTrue(world.events)
        for event in world.events:
            self.assertIn(event.faction, world.factions)
            self.assertFalse(event.faction.startswith("Faction"))

    def test_ai_candidate_is_used_when_valid(self):
        fake_openai_module = types.SimpleNamespace(
            OpenAI=lambda api_key=None: _FakeOpenAIClient("Altherand")
        )

        with patch("src.factions.faction_naming.AI_FACTION_NAMING_ENABLED", True), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False), \
                patch.dict(sys.modules, {"openai": fake_openai_module}):
            identity = generate_faction_identities(1, naming_seed="ai_case")[0]

        self.assertEqual(identity.culture_name, "Altherand")
        self.assertEqual(identity.display_name, "Altherand Band")
        self.assertTrue(identity.ai_generated)
        self.assertEqual(identity.generation_method, "ai_fused_sources")

    def test_ai_candidate_falls_back_when_invalid_or_historical(self):
        fake_openai_module = types.SimpleNamespace(
            OpenAI=lambda api_key=None: _FakeOpenAIClient("Qin")
        )

        with patch("src.factions.faction_naming.AI_FACTION_NAMING_ENABLED", True), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False), \
                patch.dict(sys.modules, {"openai": fake_openai_module}):
            identity = generate_faction_identities(1, naming_seed="ai_fallback_case")[0]

        self.assertFalse(identity.ai_generated)
        self.assertNotEqual(identity.culture_name, "Qin")
        self.assertEqual(identity.generation_method, "curated_source_fusion")

    def test_ai_candidate_retries_after_awkward_output(self):
        fake_openai_module = types.SimpleNamespace(
            OpenAI=lambda api_key=None: _FakeOpenAIClient(["Qiaxakaar", "Veloranthi"])
        )

        with patch("src.factions.faction_naming.AI_FACTION_NAMING_ENABLED", True), \
                patch("src.factions.faction_naming.AI_FACTION_NAMING_MAX_ATTEMPTS", 2), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False), \
                patch.dict(sys.modules, {"openai": fake_openai_module}):
            identity = generate_faction_identities(1, naming_seed="ai_retry_case")[0]

        self.assertEqual(identity.culture_name, "Veloranthi")
        self.assertTrue(identity.ai_generated)
        self.assertEqual(identity.generation_method, "ai_fused_sources")

    def test_ai_candidate_falls_back_when_quality_gate_rejects_all_attempts(self):
        fake_openai_module = types.SimpleNamespace(
            OpenAI=lambda api_key=None: _FakeOpenAIClient(["Qiaxakaar", "Zhaoxnia", "Xazjion"])
        )

        with patch("src.factions.faction_naming.AI_FACTION_NAMING_ENABLED", True), \
                patch("src.factions.faction_naming.AI_FACTION_NAMING_MAX_ATTEMPTS", 3), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False), \
                patch.dict(sys.modules, {"openai": fake_openai_module}):
            identity = generate_faction_identities(1, naming_seed="ai_quality_fallback")[0]

        self.assertFalse(identity.ai_generated)
        self.assertEqual(identity.generation_method, "curated_source_fusion")


if __name__ == "__main__":
    unittest.main()
