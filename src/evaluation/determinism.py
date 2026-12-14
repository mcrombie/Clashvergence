"""Plain language:
    Check whether seeded runs and resumed histories agree.

Technical role:
    Drive independent workers and compare per-turn digests, terminal state and exported
    reports.

Process-isolated, byte-for-byte determinism evaluation.

This module intentionally does not assign a quality score to a simulation.
It executes declared seeds and configurations in fresh interpreters, compares
the declared artifacts as raw bytes, and publishes every mismatch.

The worker entry point is private to the harness but remains a normal Python
module invocation so that PYTHONHASHSEED is fixed before interpreter startup::

    python -m src.evaluation.determinism --worker-mode fresh ...
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import traceback
from typing import Any, Iterable, Mapping, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
DETERMINISM_SCHEMA_VERSION = 1
DEFAULT_PYTHON_HASH_SEEDS = ("11", "22", "33")
DEFAULT_ARTIFACT_NAMES = (
    "final_state.json",
    "turn_digests.jsonl",
    "results.txt",
    "chronicle.txt",
    "interpretive_narrative_input.json",
    "simulation_view.html",
)
SUPPORTED_ARTIFACT_NAMES = frozenset(DEFAULT_ARTIFACT_NAMES)


@dataclass(frozen=True)
class DeterminismCase:
    """One frozen simulation configuration tested for every declared seed."""

    id: str
    map_name: str
    num_factions: int
    num_turns: int
    map_generation_config: dict[str, Any] = field(default_factory=dict)
    split_turn: int | None = None
    randomize_order: bool = True

    @classmethod
    def from_value(
        cls,
        value: "DeterminismCase | Mapping[str, Any]",
        *,
        index: int,
    ) -> "DeterminismCase":
        if isinstance(value, cls):
            case = value
        else:
            outer = dict(value)
            nested = outer.get("config")
            data = dict(nested) if isinstance(nested, Mapping) else dict(outer)
            case_id = str(
                outer.get("id")
                or data.get("id")
                or f"case-{index + 1:02d}"
            )
            map_name = str(data.get("map_name") or data.get("map") or "")
            num_factions = data.get("num_factions", data.get("factions"))
            num_turns = data.get("num_turns", data.get("turns"))
            map_config = data.get("map_generation_config") or data.get("map_config") or {}
            case = cls(
                id=case_id,
                map_name=map_name,
                num_factions=int(num_factions),
                num_turns=int(num_turns),
                map_generation_config=dict(map_config),
                split_turn=(
                    int(data["split_turn"])
                    if data.get("split_turn") is not None
                    else None
                ),
                randomize_order=bool(data.get("randomize_order", True)),
            )
        case.validate()
        return case

    def validate(self) -> None:
        if not self.id.strip():
            raise ValueError("Determinism case id must not be empty.")
        if not self.map_name.strip():
            raise ValueError(f"Determinism case {self.id!r} has no map name.")
        if self.num_factions < 1:
            raise ValueError(f"Determinism case {self.id!r} needs at least one faction.")
        if self.num_turns < 1:
            raise ValueError(f"Determinism case {self.id!r} needs at least one turn.")
        split_turn = self.resolved_split_turn
        if not 0 < split_turn < self.num_turns:
            raise ValueError(
                f"Determinism case {self.id!r} split_turn must be between "
                f"1 and {self.num_turns - 1}; got {split_turn}."
            )

    @property
    def resolved_split_turn(self) -> int:
        if self.split_turn is not None:
            return self.split_turn
        return max(1, self.num_turns // 2)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["split_turn"] = self.resolved_split_turn
        return payload


def run_determinism_suite(
    *,
    cases: Iterable[DeterminismCase | Mapping[str, Any]],
    seed_list: Sequence[str],
    output_dir: str | Path,
    python_hash_seeds: Sequence[str | int] = DEFAULT_PYTHON_HASH_SEEDS,
    artifact_names: Sequence[str] = DEFAULT_ARTIFACT_NAMES,
    commit_hash: str | None = None,
    config_hash: str | None = None,
    python_executable: str | Path | None = None,
) -> dict[str, Any]:
    """Run and publish the declared byte-determinism matrix.

    The first hash-salt replica is the reference.  Every remaining fresh
    replica plus one save/exit/restore replica is compared with it.  Existing
    suite output is rejected so that a failed run cannot be silently replaced.
    """

    normalized_cases = [
        DeterminismCase.from_value(value, index=index)
        for index, value in enumerate(cases)
    ]
    if not normalized_cases:
        raise ValueError("At least one determinism case is required.")

    normalized_seeds = [str(seed) for seed in seed_list]
    if not normalized_seeds:
        raise ValueError("At least one determinism seed is required.")
    if len(set(normalized_seeds)) != len(normalized_seeds):
        raise ValueError("The determinism seed list contains duplicates.")

    normalized_hash_seeds = [_validate_hash_seed(value) for value in python_hash_seeds]
    if not normalized_hash_seeds:
        raise ValueError("At least one PYTHONHASHSEED value is required.")
    if len(set(normalized_hash_seeds)) != len(normalized_hash_seeds):
        raise ValueError("The PYTHONHASHSEED list contains duplicates.")

    normalized_artifacts = _validate_artifact_names(artifact_names)
    suite_dir = Path(output_dir).resolve()
    if suite_dir.exists() and any(suite_dir.iterdir()):
        raise FileExistsError(
            f"Determinism output directory is not empty: {suite_dir}"
        )
    suite_dir.mkdir(parents=True, exist_ok=True)

    resolved_commit_hash = commit_hash or _resolve_commit_hash()
    suite_identity = {
        "cases": [case.to_dict() for case in normalized_cases],
        "seed_list": normalized_seeds,
        "python_hash_seeds": normalized_hash_seeds,
        "artifact_names": normalized_artifacts,
    }
    resolved_config_hash = config_hash or _sha256_bytes(
        _canonical_json_bytes(suite_identity, trailing_newline=False)
    )
    executable = str(Path(python_executable or sys.executable).resolve())

    suite_spec = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "commit_hash": resolved_commit_hash,
        "config_hash": resolved_config_hash,
        **suite_identity,
    }
    _write_json(suite_dir / "suite-spec.json", suite_spec)

    seed_results: list[dict[str, Any]] = []
    all_comparisons: list[dict[str, Any]] = []
    for seed_index, seed in enumerate(normalized_seeds, start=1):
        seed_dir = suite_dir / f"seed-{seed_index:03d}-{_path_label(seed)}"
        case_results: list[dict[str, Any]] = []
        for case_index, case in enumerate(normalized_cases, start=1):
            case_dir = seed_dir / f"case-{case_index:02d}-{_path_label(case.id)}"
            case_config = case.to_dict()
            case_config_hash = _sha256_bytes(
                _canonical_json_bytes(case_config, trailing_newline=False)
            )
            base_spec = {
                "schema_version": DETERMINISM_SCHEMA_VERSION,
                "commit_hash": resolved_commit_hash,
                "config_hash": resolved_config_hash,
                "case_config_hash": case_config_hash,
                "case": case_config,
                "seed": seed,
                "artifact_names": normalized_artifacts,
            }

            replicas: list[dict[str, Any]] = []
            for hash_seed in normalized_hash_seeds:
                replica_name = f"fresh-pyhash-{hash_seed}"
                replica_dir = case_dir / replica_name
                worker_spec = {
                    **base_spec,
                    "replica": replica_name,
                    "replica_kind": "fresh",
                    "python_hash_seed": hash_seed,
                }
                replicas.append(
                    _run_worker_replica(
                        worker_spec,
                        replica_dir,
                        worker_modes=("fresh",),
                        python_executable=executable,
                    )
                )

            split_hash_seed = normalized_hash_seeds[0]
            split_name = f"split-pyhash-{split_hash_seed}"
            split_dir = case_dir / split_name
            split_spec = {
                **base_spec,
                "replica": split_name,
                "replica_kind": "split",
                "python_hash_seed": split_hash_seed,
            }
            split_result = _run_worker_replica(
                split_spec,
                split_dir,
                worker_modes=("split-start", "split-resume"),
                python_executable=executable,
            )
            replicas.append(split_result)

            reference = replicas[0]
            comparisons = []
            for candidate in replicas[1:]:
                comparison = _compare_replicas(
                    reference,
                    candidate,
                    artifact_names=normalized_artifacts,
                )
                comparisons.append(comparison)
                all_comparisons.extend(comparison["artifacts"])

            case_status = (
                "passed"
                if all(replica["status"] == "completed" for replica in replicas)
                and all(item["status"] == "passed" for item in comparisons)
                else "failed"
            )
            case_results.append(
                {
                    "case_id": case.id,
                    "case_config_hash": case_config_hash,
                    "status": case_status,
                    "reference_replica": reference["replica"],
                    "replicas": replicas,
                    "comparisons": comparisons,
                }
            )

        seed_results.append(
            {
                "seed": seed,
                "status": (
                    "passed"
                    if all(case["status"] == "passed" for case in case_results)
                    else "failed"
                ),
                "cases": case_results,
            }
        )

    passed_comparisons = sum(
        comparison["status"] == "passed" for comparison in all_comparisons
    )
    passed_seeds = sum(seed["status"] == "passed" for seed in seed_results)
    summary = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "measurement": "byte_determinism",
        "status": "passed" if passed_seeds == len(seed_results) else "failed",
        "commit_hash": resolved_commit_hash,
        "config_hash": resolved_config_hash,
        "seed_list": normalized_seeds,
        "python_hash_seeds": normalized_hash_seeds,
        "artifact_names": normalized_artifacts,
        "counts": {
            "passed_seeds": passed_seeds,
            "declared_seeds": len(seed_results),
            "passed_artifact_comparisons": passed_comparisons,
            "declared_artifact_comparisons": len(all_comparisons),
        },
        "seeds": seed_results,
    }
    _write_json(suite_dir / "summary.json", summary)
    return summary


def _run_worker_replica(
    worker_spec: dict[str, Any],
    replica_dir: Path,
    *,
    worker_modes: Sequence[str],
    python_executable: str,
) -> dict[str, Any]:
    replica_dir.mkdir(parents=True, exist_ok=False)
    spec_path = replica_dir / "worker-spec.json"
    _write_json(spec_path, worker_spec)

    process_records: list[dict[str, Any]] = []
    status = "completed"
    for mode in worker_modes:
        record = _invoke_worker(
            mode=mode,
            spec_path=spec_path,
            replica_dir=replica_dir,
            python_executable=python_executable,
            python_hash_seed=worker_spec["python_hash_seed"],
        )
        process_records.append(record)
        if record["returncode"] != 0:
            status = "worker_failed"
            break

    artifacts = _artifact_manifest(replica_dir, worker_spec["artifact_names"])
    if any(not item["exists"] for item in artifacts):
        status = "worker_failed"
    process_payload = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "status": status,
        "replica": worker_spec["replica"],
        "processes": process_records,
    }
    _write_json(replica_dir / "process.json", process_payload)
    return {
        "replica": worker_spec["replica"],
        "replica_kind": worker_spec["replica_kind"],
        "python_hash_seed": worker_spec["python_hash_seed"],
        "status": status,
        "artifact_dir": str(replica_dir),
        "artifacts": artifacts,
        "processes": process_records,
    }


def _invoke_worker(
    *,
    mode: str,
    spec_path: Path,
    replica_dir: Path,
    python_executable: str,
    python_hash_seed: str,
) -> dict[str, Any]:
    command = [
        python_executable,
        "-m",
        "src.evaluation.determinism",
        "--worker-mode",
        mode,
        "--spec",
        str(spec_path),
        "--output-dir",
        str(replica_dir),
    ]
    environment = os.environ.copy()
    environment.update(
        {
            "PYTHONHASHSEED": python_hash_seed,
            "PYTHONUTF8": "1",
            "CLASHVERGENCE_ENABLE_AI_INTERPRETATION": "0",
            "CLASHVERGENCE_ENABLE_AI_FACTION_NAMING": "0",
            # Keep local .env loading from reintroducing credentials.  The
            # worker never calls an AI generation function in any case.
            "OPENAI_API_KEY": "",
        }
    )
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        check=False,
    )
    (replica_dir / f"{mode}.stdout.txt").write_bytes(completed.stdout)
    (replica_dir / f"{mode}.stderr.txt").write_bytes(completed.stderr)
    return {
        "mode": mode,
        "returncode": completed.returncode,
        "stdout_bytes": len(completed.stdout),
        "stderr_bytes": len(completed.stderr),
    }


def _worker(mode: str, spec_path: Path, output_dir: Path) -> None:
    spec = _read_json(spec_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    actual_hash_seed = os.getenv("PYTHONHASHSEED")
    if actual_hash_seed != spec["python_hash_seed"]:
        raise RuntimeError(
            "Worker PYTHONHASHSEED does not match its frozen spec: "
            f"{actual_hash_seed!r} != {spec['python_hash_seed']!r}."
        )

    metadata = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "status": "running",
        "worker_mode": mode,
        "replica": spec["replica"],
        "replica_kind": spec["replica_kind"],
        "seed": spec["seed"],
        "python_hash_seed": actual_hash_seed,
        "case": spec["case"],
        "case_config_hash": spec["case_config_hash"],
        "config_hash": spec["config_hash"],
        "commit_hash": spec["commit_hash"],
        "python": {
            "executable": sys.executable,
            "version": sys.version,
            "implementation": sys.implementation.name,
        },
        "ai_enabled": False,
    }
    _write_json(output_dir / f"{mode}.metadata.json", metadata)

    try:
        if mode == "fresh":
            _worker_fresh(spec, output_dir)
        elif mode == "split-start":
            _worker_split_start(spec, output_dir)
        elif mode == "split-resume":
            _worker_split_resume(spec, output_dir)
        else:
            raise ValueError(f"Unsupported determinism worker mode: {mode}")
    except Exception as error:
        metadata["status"] = "failed"
        metadata["error"] = {
            "type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
        _write_json(output_dir / f"{mode}.metadata.json", metadata)
        raise
    else:
        metadata["status"] = "completed"
        _write_json(output_dir / f"{mode}.metadata.json", metadata)


def _worker_fresh(spec: dict[str, Any], output_dir: Path) -> None:
    world, starting_treasuries, setup_lines = _create_initial_world(spec)
    digest_records = [_capture_turn_digest(world, phase="initial")]
    _advance_world(
        world,
        count=int(spec["case"]["num_turns"]),
        randomize_order=bool(spec["case"].get("randomize_order", True)),
        digest_records=digest_records,
    )
    _write_artifacts(
        world,
        spec=spec,
        output_dir=output_dir,
        starting_treasuries=starting_treasuries,
        setup_lines=setup_lines,
        digest_records=digest_records,
    )


def _worker_split_start(spec: dict[str, Any], output_dir: Path) -> None:
    from src.geography.maps import MAPS
    from src.geography.map_generator import is_generated_map_name
    from src.persistence.world_serialization import serialize_world

    world, starting_treasuries, setup_lines = _create_initial_world(spec)
    digest_records = [_capture_turn_digest(world, phase="initial")]
    split_turn = int(spec["case"]["split_turn"])
    _advance_world(
        world,
        count=split_turn,
        randomize_order=bool(spec["case"].get("randomize_order", True)),
        digest_records=digest_records,
    )
    _write_turn_digests(output_dir / "turn_digests.jsonl", digest_records)
    checkpoint = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "case_config_hash": spec["case_config_hash"],
        "seed": spec["seed"],
        "split_turn": split_turn,
        "starting_treasuries": starting_treasuries,
        "setup_lines": setup_lines,
        "world": serialize_world(world),
        "map_definition": (
            copy.deepcopy(MAPS[world.map_name])
            if is_generated_map_name(world.map_name)
            else None
        ),
    }
    _write_json(output_dir / "checkpoint.json", checkpoint)


def _worker_split_resume(spec: dict[str, Any], output_dir: Path) -> None:
    from src.geography.maps import MAPS
    from src.persistence.world_serialization import deserialize_world

    checkpoint = _read_json(output_dir / "checkpoint.json")
    if checkpoint.get("case_config_hash") != spec["case_config_hash"]:
        raise ValueError("Checkpoint case config hash does not match worker spec.")
    if checkpoint.get("seed") != spec["seed"]:
        raise ValueError("Checkpoint seed does not match worker spec.")
    map_definition = checkpoint.get("map_definition")
    if map_definition is not None:
        MAPS[str(spec["case"]["map_name"])] = map_definition

    # deserialize_world restores the exact PRNG state before continuation.
    world = deserialize_world(checkpoint["world"])
    digest_records = _read_jsonl(output_dir / "turn_digests.jsonl")
    remaining_turns = int(spec["case"]["num_turns"]) - int(checkpoint["split_turn"])
    _advance_world(
        world,
        count=remaining_turns,
        randomize_order=bool(spec["case"].get("randomize_order", True)),
        digest_records=digest_records,
    )
    _write_artifacts(
        world,
        spec=spec,
        output_dir=output_dir,
        starting_treasuries=dict(checkpoint["starting_treasuries"]),
        setup_lines=list(checkpoint["setup_lines"]),
        digest_records=digest_records,
    )


def _create_initial_world(
    spec: dict[str, Any],
) -> tuple[Any, dict[str, int], list[str]]:
    from src.reporting.results_report import build_simulation_setup
    from src.core.world import create_world

    case = spec["case"]
    seed = str(spec["seed"])
    # This explicit boundary call is deliberate even though create_world now
    # also owns seed semantics.  No code may consume the simulation PRNG between
    # this point and world construction.
    random.seed(seed)
    world = create_world(
        map_name=case["map_name"],
        num_factions=int(case["num_factions"]),
        map_generation_config=dict(case.get("map_generation_config") or {}),
        seed=seed,
        allow_ai_faction_naming=False,
    )
    starting_treasuries = {
        faction_name: faction.treasury
        for faction_name, faction in world.factions.items()
    }
    setup_lines = build_simulation_setup(
        world,
        case["map_name"],
        int(case["num_turns"]),
        starting_treasuries,
    )
    return world, starting_treasuries, setup_lines


def _advance_world(
    world: Any,
    *,
    count: int,
    randomize_order: bool,
    digest_records: list[dict[str, Any]],
) -> None:
    from src.core.simulation import run_turn

    for _ in range(count):
        run_turn(
            world,
            randomize_order=randomize_order,
            verbose=False,
        )
        digest_records.append(_capture_turn_digest(world, phase="turn_complete"))


def _capture_turn_digest(world: Any, *, phase: str) -> dict[str, Any]:
    from src.persistence.world_serialization import serialize_world

    payload = serialize_world(world)
    rng_state = payload.get("rng_state")
    state_without_rng = dict(payload)
    state_without_rng.pop("rng_state", None)
    return {
        "phase": phase,
        "turn": int(world.turn),
        "state_sha256": _sha256_bytes(
            _canonical_json_bytes(state_without_rng, trailing_newline=False)
        ),
        "rng_state_sha256": _sha256_bytes(
            _canonical_json_bytes(rng_state, trailing_newline=False)
        ),
    }


def _write_artifacts(
    world: Any,
    *,
    spec: dict[str, Any],
    output_dir: Path,
    starting_treasuries: dict[str, int],
    setup_lines: list[str],
    digest_records: list[dict[str, Any]],
) -> None:
    from src.persistence.world_serialization import deserialize_world, serialize_world

    case = spec["case"]
    artifact_names = set(spec["artifact_names"])
    final_payload = serialize_world(world)

    def cloned_world() -> Any:
        # Each product builder receives a new world and the sealed final PRNG
        # state.  A renderer mutation therefore cannot affect another product.
        return deserialize_world(copy.deepcopy(final_payload))

    if "final_state.json" in artifact_names:
        _write_json(output_dir / "final_state.json", final_payload)
    if "turn_digests.jsonl" in artifact_names:
        _write_turn_digests(output_dir / "turn_digests.jsonl", digest_records)
    if "results.txt" in artifact_names:
        from src.reporting.results_report import build_results_report

        results = build_results_report(
            cloned_world(),
            case["map_name"],
            int(case["num_turns"]),
            starting_treasuries,
            setup_lines=setup_lines,
        )
        _write_text(output_dir / "results.txt", results)
    if "chronicle.txt" in artifact_names:
        from src.reporting.chronicle import build_chronicle

        _write_text(output_dir / "chronicle.txt", build_chronicle(cloned_world()))
    if "interpretive_narrative_input.json" in artifact_names:
        from src.narrative.narrative_summary import build_ai_interpretation_summary

        summary = build_ai_interpretation_summary(
            cloned_world(),
            map_name=case["map_name"],
            num_turns=int(case["num_turns"]),
        )
        _write_json(output_dir / "interpretive_narrative_input.json", summary)
    if "simulation_view.html" in artifact_names:
        from src.visualization.simulation_viewer.viewer import render_simulation_html

        _write_text(
            output_dir / "simulation_view.html",
            render_simulation_html(cloned_world()),
        )

    manifest = {
        "schema_version": DETERMINISM_SCHEMA_VERSION,
        "commit_hash": spec["commit_hash"],
        "config_hash": spec["config_hash"],
        "case_config_hash": spec["case_config_hash"],
        "seed": spec["seed"],
        "python_hash_seed": spec["python_hash_seed"],
        "artifacts": _artifact_manifest(output_dir, spec["artifact_names"]),
    }
    _write_json(output_dir / "artifact-manifest.json", manifest)


def _compare_replicas(
    reference: dict[str, Any],
    candidate: dict[str, Any],
    *,
    artifact_names: Sequence[str],
) -> dict[str, Any]:
    reference_dir = Path(reference["artifact_dir"])
    candidate_dir = Path(candidate["artifact_dir"])
    artifact_results = [
        _compare_artifact(reference_dir / name, candidate_dir / name, name=name)
        for name in artifact_names
    ]
    return {
        "reference_replica": reference["replica"],
        "candidate_replica": candidate["replica"],
        "status": (
            "passed"
            if all(item["status"] == "passed" for item in artifact_results)
            else "failed"
        ),
        "artifacts": artifact_results,
    }


def _compare_artifact(reference_path: Path, candidate_path: Path, *, name: str) -> dict[str, Any]:
    reference_exists = reference_path.is_file()
    candidate_exists = candidate_path.is_file()
    result: dict[str, Any] = {
        "artifact": name,
        "status": "failed",
        "reference_exists": reference_exists,
        "candidate_exists": candidate_exists,
    }
    if not reference_exists or not candidate_exists:
        result["reason"] = "missing_artifact"
        return result

    reference = reference_path.read_bytes()
    candidate = candidate_path.read_bytes()
    result.update(
        {
            "reference_sha256": _sha256_bytes(reference),
            "candidate_sha256": _sha256_bytes(candidate),
            "reference_bytes": len(reference),
            "candidate_bytes": len(candidate),
        }
    )
    if reference == candidate:
        result["status"] = "passed"
        result["first_differing_byte"] = None
        return result

    result["reason"] = "byte_mismatch"
    result["first_differing_byte"] = _first_differing_byte(reference, candidate)
    if name.endswith(".json"):
        result["first_structural_difference"] = _json_structural_difference(
            reference,
            candidate,
        )
    elif name.endswith(".jsonl"):
        divergence = _jsonl_structural_difference(reference, candidate)
        result["first_structural_difference"] = divergence.get("difference")
        result["earliest_divergent_turn"] = divergence.get("turn")
        result["earliest_divergent_phase"] = divergence.get("phase")

    if name == "turn_digests.jsonl":
        result.update(_final_rng_hashes(reference, candidate))
    return result


def _artifact_manifest(output_dir: Path, artifact_names: Sequence[str]) -> list[dict[str, Any]]:
    manifest = []
    for name in artifact_names:
        path = output_dir / name
        exists = path.is_file()
        item: dict[str, Any] = {"name": name, "exists": exists}
        if exists:
            data = path.read_bytes()
            item.update({"bytes": len(data), "sha256": _sha256_bytes(data)})
        manifest.append(item)
    return manifest


def _json_structural_difference(reference: bytes, candidate: bytes) -> dict[str, Any]:
    try:
        expected = json.loads(reference.decode("utf-8"))
        actual = json.loads(candidate.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return {
            "json_pointer": "",
            "reason": "invalid_json",
            "detail": str(error),
        }
    difference = _first_json_difference(expected, actual)
    return difference or {
        "json_pointer": "",
        "reason": "encoding_only",
    }


def _jsonl_structural_difference(reference: bytes, candidate: bytes) -> dict[str, Any]:
    try:
        expected_records = [
            json.loads(line)
            for line in reference.decode("utf-8").splitlines()
            if line.strip()
        ]
        actual_records = [
            json.loads(line)
            for line in candidate.decode("utf-8").splitlines()
            if line.strip()
        ]
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return {
            "turn": None,
            "phase": None,
            "difference": {
                "json_pointer": "",
                "reason": "invalid_jsonl",
                "detail": str(error),
            },
        }

    limit = min(len(expected_records), len(actual_records))
    for index in range(limit):
        if expected_records[index] == actual_records[index]:
            continue
        expected = expected_records[index]
        actual = actual_records[index]
        difference = _first_json_difference(
            expected,
            actual,
            pointer=f"/records/{index}",
        )
        return {
            "turn": expected.get("turn", actual.get("turn")),
            "phase": expected.get("phase", actual.get("phase")),
            "difference": difference,
        }
    if len(expected_records) != len(actual_records):
        extra = (
            expected_records[limit]
            if len(expected_records) > limit
            else actual_records[limit]
        )
        return {
            "turn": extra.get("turn"),
            "phase": extra.get("phase"),
            "difference": {
                "json_pointer": f"/records/{limit}",
                "reason": "missing_record",
                "reference_record_count": len(expected_records),
                "candidate_record_count": len(actual_records),
            },
        }
    return {
        "turn": None,
        "phase": None,
        "difference": {
            "json_pointer": "",
            "reason": "encoding_only",
        },
    }


def _first_json_difference(
    expected: Any,
    actual: Any,
    *,
    pointer: str = "",
) -> dict[str, Any] | None:
    if type(expected) is not type(actual):
        return {
            "json_pointer": pointer,
            "reason": "type_mismatch",
            "reference": _preview(expected),
            "candidate": _preview(actual),
        }
    if isinstance(expected, dict):
        expected_keys = set(expected)
        actual_keys = set(actual)
        missing = sorted(expected_keys - actual_keys)
        if missing:
            key = missing[0]
            return {
                "json_pointer": _join_json_pointer(pointer, key),
                "reason": "missing_in_candidate",
                "reference": _preview(expected[key]),
            }
        extra = sorted(actual_keys - expected_keys)
        if extra:
            key = extra[0]
            return {
                "json_pointer": _join_json_pointer(pointer, key),
                "reason": "missing_in_reference",
                "candidate": _preview(actual[key]),
            }
        for key in sorted(expected_keys):
            difference = _first_json_difference(
                expected[key],
                actual[key],
                pointer=_join_json_pointer(pointer, key),
            )
            if difference is not None:
                return difference
        return None
    if isinstance(expected, list):
        limit = min(len(expected), len(actual))
        for index in range(limit):
            difference = _first_json_difference(
                expected[index],
                actual[index],
                pointer=_join_json_pointer(pointer, str(index)),
            )
            if difference is not None:
                return difference
        if len(expected) != len(actual):
            return {
                "json_pointer": _join_json_pointer(pointer, str(limit)),
                "reason": "list_length_mismatch",
                "reference_length": len(expected),
                "candidate_length": len(actual),
            }
        return None
    if expected != actual:
        return {
            "json_pointer": pointer,
            "reason": "value_mismatch",
            "reference": _preview(expected),
            "candidate": _preview(actual),
        }
    return None


def _final_rng_hashes(reference: bytes, candidate: bytes) -> dict[str, Any]:
    def last_hash(data: bytes) -> str | None:
        try:
            records = [
                json.loads(line)
                for line in data.decode("utf-8").splitlines()
                if line.strip()
            ]
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return records[-1].get("rng_state_sha256") if records else None

    return {
        "reference_final_rng_state_sha256": last_hash(reference),
        "candidate_final_rng_state_sha256": last_hash(candidate),
    }


def _validate_hash_seed(value: str | int) -> str:
    text = str(value)
    if not text.isdigit() or not 0 <= int(text) <= 4_294_967_295:
        raise ValueError(
            "PYTHONHASHSEED values must be decimal integers from 0 through 4294967295."
        )
    return text


def _validate_artifact_names(values: Sequence[str]) -> list[str]:
    artifacts = [str(value) for value in values]
    if not artifacts:
        raise ValueError("At least one determinism artifact is required.")
    if len(set(artifacts)) != len(artifacts):
        raise ValueError("The determinism artifact list contains duplicates.")
    unsupported = sorted(set(artifacts) - SUPPORTED_ARTIFACT_NAMES)
    if unsupported:
        raise ValueError(
            "Unsupported determinism artifact(s): " + ", ".join(unsupported)
        )
    return artifacts


def _resolve_commit_hash() -> str:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("Unable to resolve producing git commit hash.") from error
    commit_hash = completed.stdout.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit_hash):
        raise RuntimeError(f"Unexpected git commit hash: {commit_hash!r}")
    return commit_hash.lower()


def _canonical_json_bytes(value: Any, *, trailing_newline: bool = True) -> bytes:
    text = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    if trailing_newline:
        text += "\n"
    return text.encode("utf-8")


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_json_bytes(value))


def _write_turn_digests(path: Path, records: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"".join(
            _canonical_json_bytes(record)
            for record in records
        )
    )


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Product builders return strings containing LF.  Reject stray CR bytes so
    # the contract cannot vary with platform newline translation.
    if "\r" in value:
        raise ValueError(f"Artifact {path.name} contains a carriage return.")
    path.write_bytes(value.encode("utf-8"))


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return payload


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not all(isinstance(record, dict) for record in records):
        raise ValueError(f"Expected JSON objects in {path}.")
    return records


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _first_differing_byte(reference: bytes, candidate: bytes) -> int:
    for index, (expected, actual) in enumerate(zip(reference, candidate)):
        if expected != actual:
            return index
    return min(len(reference), len(candidate))


def _join_json_pointer(pointer: str, component: str) -> str:
    escaped = str(component).replace("~", "~0").replace("/", "~1")
    return f"{pointer}/{escaped}"


def _preview(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= 160 else value[:157] + "..."
    rendered = repr(value)
    return rendered if len(rendered) <= 160 else rendered[:157] + "..."


def _path_label(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.")
    if not cleaned:
        cleaned = "value"
    suffix = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"{cleaned[:48]}-{suffix}"


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clashvergence determinism worker")
    parser.add_argument(
        "--worker-mode",
        required=True,
        choices=("fresh", "split-start", "split-resume"),
    )
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    _worker(args.worker_mode, args.spec.resolve(), args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
