"""Plain language:
    Protect the behavior of reproducible simulation output.

Technical role:
    Exercise comparisons between fresh and resumed evaluation runs through regression
    cases.
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import shutil
from types import SimpleNamespace

from src.evaluation.determinism import (
    DEFAULT_ARTIFACT_NAMES,
    _compare_artifact,
    run_determinism_suite,
)
from src.reporting.metrics import analyze_competition_metrics
from src.core.world import create_world
from src.persistence.world_serialization import deserialize_world, serialize_world


def test_create_world_seed_controls_global_simulation_rng():
    previous_state = random.getstate()
    try:
        random.seed("unrelated-first-state")
        first = serialize_world(
            create_world(
                map_name="thirteen_region_ring",
                num_factions=4,
                seed="construction-owned-seed",
                allow_ai_faction_naming=False,
            )
        )

        random.seed("unrelated-second-state")
        second = serialize_world(
            create_world(
                map_name="thirteen_region_ring",
                num_factions=4,
                seed="construction-owned-seed",
                allow_ai_faction_naming=False,
            )
        )

        assert first == second
    finally:
        random.setstate(previous_state)


def test_world_round_trip_restores_exact_prng_continuation():
    previous_state = random.getstate()
    try:
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="resume-rng-state",
            allow_ai_faction_naming=False,
        )
        payload = serialize_world(world)
        expected_next_draws = [random.random() for _ in range(5)]

        random.seed("wrong-continuation")
        restored = deserialize_world(payload)

        assert restored.random_seed == "resume-rng-state"
        assert [random.random() for _ in range(5)] == expected_next_draws
        assert isinstance(payload["rng_state"], list)
    finally:
        random.setstate(previous_state)


def test_competition_metric_faction_mapping_has_stable_sorted_order():
    world = SimpleNamespace(
        factions={"Zulu": object(), "Alpha": object(), "Mu": object()},
        metrics=[],
    )

    result = analyze_competition_metrics(world)

    assert list(result["eliminations"]) == ["Alpha", "Mu", "Zulu"]


def test_artifact_mismatch_reports_byte_offset_and_json_pointer():
    scratch_dir = Path("reports/.test_evaluation_determinism_compare")
    if scratch_dir.exists():
        shutil.rmtree(scratch_dir)
    scratch_dir.mkdir(parents=True)
    try:
        reference = scratch_dir / "reference.json"
        candidate = scratch_dir / "candidate.json"
        reference.write_bytes(b'{"outer":{"value":1}}\n')
        candidate.write_bytes(b'{"outer":{"value":2}}\n')

        result = _compare_artifact(reference, candidate, name="final_state.json")

        assert result["status"] == "failed"
        assert result["reason"] == "byte_mismatch"
        assert isinstance(result["first_differing_byte"], int)
        assert result["first_structural_difference"]["json_pointer"] == "/outer/value"
    finally:
        if scratch_dir.exists():
            shutil.rmtree(scratch_dir)


def test_suite_compares_fresh_hash_salts_and_true_split_process():
    output_dir = Path("reports/.test_evaluation_determinism_suite")
    if output_dir.exists():
        shutil.rmtree(output_dir)
    try:
        summary = run_determinism_suite(
            cases=[
                {
                    "id": "tiny-static",
                    "map_name": "thirteen_region_ring",
                    "num_factions": 4,
                    "turns": 2,
                    "split_turn": 1,
                    "randomize_order": True,
                }
            ],
            seed_list=["determinism-test-seed"],
            output_dir=output_dir,
            python_hash_seeds=("11", "22"),
            commit_hash="a" * 40,
            config_hash="b" * 64,
        )

        assert summary["status"] == "passed"
        assert summary["counts"] == {
            "passed_seeds": 1,
            "declared_seeds": 1,
            "passed_artifact_comparisons": 12,
            "declared_artifact_comparisons": 12,
        }

        case_result = summary["seeds"][0]["cases"][0]
        assert case_result["status"] == "passed"
        assert [replica["replica_kind"] for replica in case_result["replicas"]] == [
            "fresh",
            "fresh",
            "split",
        ]
        assert len(case_result["replicas"][-1]["processes"]) == 2

        for replica in case_result["replicas"]:
            replica_dir = Path(replica["artifact_dir"])
            assert all((replica_dir / name).is_file() for name in DEFAULT_ARTIFACT_NAMES)
            worker_spec = json.loads((replica_dir / "worker-spec.json").read_text(encoding="utf-8"))
            assert worker_spec["seed"] == "determinism-test-seed"
            assert worker_spec["commit_hash"] == "a" * 40
            assert worker_spec["config_hash"] == "b" * 64

            final_state = json.loads((replica_dir / "final_state.json").read_text(encoding="utf-8"))
            assert final_state["rng_state"]
            digest_lines = (replica_dir / "turn_digests.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            assert len(digest_lines) == 3
            assert json.loads(digest_lines[0])["phase"] == "initial"
            assert json.loads(digest_lines[-1])["turn"] == 2

        split_dir = Path(case_result["replicas"][-1]["artifact_dir"])
        assert (split_dir / "checkpoint.json").is_file()
    finally:
        if output_dir.exists():
            shutil.rmtree(output_dir)
