# Plain language:
#     Run the performance matrix in isolated processes.
#
# Technical role:
#     Coordinate workload workers and aggregate timings and long-run memory measurements.

"""Fresh-process performance matrix and long-run memory runner."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence
import argparse
import json
import os
import statistics
import subprocess
import sys
import traceback

from src.evaluation.artifacts import canonical_json_sha256, write_canonical_json
from src.evaluation.performance import (
    COMPLETED,
    PerformanceObservation,
    classify_scaling,
)


PERFORMANCE_SUITE_SCHEMA = "clashvergence.performance_suite/1"


def _require_suite_spec_sha256(spec: Mapping[str, Any]) -> str:
    digest = spec.get("suite_spec_sha256")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        raise ValueError("worker spec requires a lowercase hexadecimal suite_spec_sha256")
    return digest


def _median_or_none(values: Sequence[int | float]) -> int | float | None:
    return statistics.median(values) if values else None


def _summarize_memory(
    records: Sequence[Mapping[str, Any]],
    *,
    expected_repetitions: int,
) -> dict[str, Any]:
    completed = [record for record in records if record.get("status") == COMPLETED]
    slopes = [
        float(record["retained_growth_slope_bytes_per_turn"])
        for record in completed
        if record.get("retained_growth_slope_bytes_per_turn") is not None
    ]
    return {
        "expected_repetitions": expected_repetitions,
        "observed_repetitions": len(records),
        "completed_repetitions": len(completed),
        "median_peak_rss_bytes": _median_or_none(
            [int(record["observed_peak_rss_bytes"]) for record in completed]
        ),
        "median_peak_minus_baseline_bytes": _median_or_none(
            [int(record["peak_minus_baseline_bytes"]) for record in completed]
        ),
        "median_ending_minus_baseline_bytes": _median_or_none(
            [int(record["ending_minus_baseline_bytes"]) for record in completed]
        ),
        "median_tracemalloc_peak_bytes": _median_or_none(
            [int(record["tracemalloc_peak_bytes"]) for record in completed]
        ),
        "median_retained_growth_slope_bytes_per_turn": _median_or_none(slopes),
        "memory_median_denominator_completed_repetitions": len(completed),
        "growth_slope_median_denominator_reported_slopes": len(slopes),
    }


def _timing_workloads(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    workloads: list[dict[str, Any]] = []
    base_map_config = dict(config["generated_map_config_base"])
    map_axis = dict(config["map_scaling_axis"])
    for region_count in map_axis["region_counts"]:
        workloads.append(
            {
                "workload_id": f"map-size-{int(region_count)}",
                "axis": "map_size",
                "scale_value": int(region_count),
                "case": {
                    "map_name": map_axis["map_name"],
                    "map_file": None,
                    "num_factions": int(map_axis["fixed_faction_count"]),
                    "map_generation_config": {
                        **base_map_config,
                        "region_count": int(region_count),
                    },
                    "randomize_order": True,
                },
            }
        )
    faction_axis = dict(config["faction_scaling_axis"])
    for faction_count in faction_axis["faction_counts"]:
        workloads.append(
            {
                "workload_id": f"faction-count-{int(faction_count)}",
                "axis": "faction_count",
                "scale_value": int(faction_count),
                "case": {
                    "map_name": faction_axis["map_name"],
                    "map_file": None,
                    "num_factions": int(faction_count),
                    "map_generation_config": {
                        **base_map_config,
                        "region_count": int(faction_axis["fixed_region_count"]),
                    },
                    "randomize_order": True,
                },
            }
        )
    return workloads


def run_performance_suite(
    *,
    config: Mapping[str, Any],
    output_dir: Path | str,
    repository_root: Path | str,
    python_executable: Path | str | None = None,
) -> dict[str, Any]:
    """Execute every declared repetition and publish raw and derived observations."""

    settings = dict(config)
    destination = Path(output_dir).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"performance output directory is not empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    root = Path(repository_root).resolve()
    executable = str(Path(python_executable or sys.executable).resolve())
    repetitions = int(settings["repetitions_per_cell"])
    seed = str(settings["seed"])
    hash_seed = str(settings["python_hash_seed"])
    suite_spec = {
        "schema": PERFORMANCE_SUITE_SCHEMA,
        "config": settings,
        "timing_workloads": _timing_workloads(settings),
    }
    suite_spec["suite_spec_sha256"] = canonical_json_sha256(suite_spec)
    write_canonical_json(destination / "suite-spec.json", suite_spec)

    observations: list[PerformanceObservation] = []
    memory_observations: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    worker_index = 0

    def invoke(spec: dict[str, Any], label: str) -> dict[str, Any] | None:
        nonlocal worker_index
        worker_index += 1
        worker_dir = destination / f"worker-{worker_index:03d}-{label}"
        worker_dir.mkdir()
        spec_path = worker_dir / "worker-spec.json"
        write_canonical_json(spec_path, spec)
        env = os.environ.copy()
        env["PYTHONHASHSEED"] = hash_seed
        env["CLASHVERGENCE_ENABLE_AI_FACTION_NAMING"] = "0"
        completed = subprocess.run(
            [
                executable,
                "-m",
                "src.evaluation.performance_suite",
                "worker",
                "--spec",
                str(spec_path),
                "--output-dir",
                str(worker_dir),
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
        )
        (worker_dir / "worker.stdout.txt").write_text(
            completed.stdout.replace("\r\n", "\n").replace("\r", "\n"),
            encoding="utf-8",
        )
        (worker_dir / "worker.stderr.txt").write_text(
            completed.stderr.replace("\r\n", "\n").replace("\r", "\n"),
            encoding="utf-8",
        )
        result_path = worker_dir / "worker-result.json"
        if not result_path.is_file():
            failures.append(
                {
                    "type": "worker-process-failure",
                    "label": label,
                    "returncode": completed.returncode,
                    "result_artifact_present": False,
                }
            )
            return None
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("suite_spec_sha256") != suite_spec["suite_spec_sha256"]:
            failures.append(
                {
                    "type": "suite-spec-digest-mismatch",
                    "label": label,
                    "expected_suite_spec_sha256": suite_spec["suite_spec_sha256"],
                    "observed_suite_spec_sha256": result.get("suite_spec_sha256"),
                }
            )
            return None
        if result.get("status") != COMPLETED:
            failures.append(
                {
                    "type": "performance-observation-failure",
                    "label": label,
                    "failure_code": result.get("failure_code"),
                    "failure_message": result.get("failure_message"),
                }
            )
        return result

    for workload in suite_spec["timing_workloads"]:
        for repetition in range(1, repetitions + 1):
            spec = {
                "schema": PERFORMANCE_SUITE_SCHEMA,
                "suite_spec_sha256": suite_spec["suite_spec_sha256"],
                "mode": "timing",
                "repository_root": str(root),
                "seed": seed,
                "workload": workload,
                "repetition": repetition,
                "warmup_turns": int(settings["warmup_turns"]),
                "measured_turns": int(settings["turns_per_repetition"]),
            }
            record = invoke(spec, f"{workload['workload_id']}-rep-{repetition:02d}")
            if record is not None:
                try:
                    observations.append(_performance_observation_from_record(record))
                except (KeyError, TypeError, ValueError) as exc:
                    failures.append(
                        {
                            "type": "invalid-performance-observation",
                            "label": f"{workload['workload_id']}-rep-{repetition:02d}",
                            "failure_code": type(exc).__name__,
                            "failure_message": str(exc),
                        }
                    )

    memory_config = dict(settings["memory"])
    for repetition in range(1, int(memory_config["process_repetitions"]) + 1):
        spec = {
            "schema": PERFORMANCE_SUITE_SCHEMA,
            "suite_spec_sha256": suite_spec["suite_spec_sha256"],
            "mode": "memory",
            "repository_root": str(root),
            "seed": seed,
            "repetition": repetition,
            "case": {
                "map_name": memory_config["map_name"],
                "map_file": None,
                "num_factions": int(memory_config["num_factions"]),
                "map_generation_config": None,
                "randomize_order": True,
            },
            "turns": int(memory_config["turns"]),
            "sample_every_turns": int(memory_config["sample_every_turns"]),
            "growth_warmup_turns": int(settings["warmup_turns"]),
        }
        record = invoke(spec, f"memory-rep-{repetition:02d}")
        if record is not None:
            memory_observations.append(record)

    map_summary = classify_scaling(
        observations,
        axis="map_size",
        declared_sizes=settings["map_scaling_axis"]["region_counts"],
        expected_repetitions_per_cell=repetitions,
    ).to_record()
    faction_summary = classify_scaling(
        observations,
        axis="faction_count",
        declared_sizes=settings["faction_scaling_axis"]["faction_counts"],
        expected_repetitions_per_cell=repetitions,
    ).to_record()
    summary = {
        "schema": PERFORMANCE_SUITE_SCHEMA,
        "status": "complete" if not failures else "fail",
        "suite_spec_sha256": suite_spec["suite_spec_sha256"],
        "timing_observation_count": len(observations),
        "expected_timing_observation_count": len(suite_spec["timing_workloads"]) * repetitions,
        "observations": [observation.to_record() for observation in observations],
        "map_size_scaling": map_summary,
        "faction_count_scaling": faction_summary,
        "memory_observations": memory_observations,
        "memory_summary": _summarize_memory(
            memory_observations,
            expected_repetitions=int(memory_config["process_repetitions"]),
        ),
        "failures": failures,
        "runtime_acceptance_ceiling": None,
        "memory_acceptance_ceiling": None,
    }
    write_canonical_json(destination / "summary.json", summary)
    return summary


def _performance_observation_from_record(record: Mapping[str, Any]) -> PerformanceObservation:
    return PerformanceObservation(
        workload_id=str(record["workload_id"]),
        scaling_axis=str(record["scaling_axis"]),
        scale_value=int(record["scale_value"]),
        repetition=int(record["repetition"]),
        requested_turns=int(record["requested_turns"]),
        completed_turns=int(record["completed_turns"]),
        elapsed_wall_nanoseconds=int(record["elapsed_wall_nanoseconds"]),
        region_count=int(record["region_count"]),
        starting_faction_count=int(record["starting_faction_count"]),
        mean_active_factions=record.get("mean_active_factions"),
        peak_active_factions=record.get("peak_active_factions"),
        active_faction_samples=tuple(record.get("active_faction_samples", ())),
        status=str(record["status"]),
        failure_code=record.get("failure_code"),
        failure_message=record.get("failure_message"),
        warmup_turns=int(record["warmup_turns"]),
        completed_warmup_turns=int(record["completed_warmup_turns"]),
    )


def _assert_declared_world_size(
    world: Any,
    *,
    case: Mapping[str, Any],
    axis: str | None = None,
    scale_value: int | None = None,
) -> None:
    """Fail the cell instead of labeling measurements with an unobserved size."""

    actual_regions = len(world.regions)
    actual_factions = len(world.factions)
    declared_factions = int(case["num_factions"])
    if actual_factions != declared_factions:
        raise RuntimeError(
            f"world-size mismatch: declared {declared_factions} factions, "
            f"created {actual_factions}"
        )
    generated_config = dict(case.get("map_generation_config") or {})
    if "region_count" in generated_config:
        declared_regions = int(generated_config["region_count"])
        if actual_regions != declared_regions:
            raise RuntimeError(
                f"world-size mismatch: declared {declared_regions} regions, "
                f"created {actual_regions}"
            )
    if axis == "map_size" and scale_value is not None and actual_regions != scale_value:
        raise RuntimeError(
            f"map-axis mismatch: cell {scale_value} created {actual_regions} regions"
        )
    if axis == "faction_count" and scale_value is not None and actual_factions != scale_value:
        raise RuntimeError(
            f"faction-axis mismatch: cell {scale_value} created {actual_factions} factions"
        )


def _worker(spec_path: Path, output_dir: Path) -> int:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    try:
        suite_spec_sha256 = _require_suite_spec_sha256(spec)
        from src.evaluation.performance import measure_memory_growth, measure_turns
        from src.evaluation.workloads import active_faction_count, create_world_for_case
        from src.core.simulation import run_turn

        if os.environ.get("PYTHONHASHSEED") is None:
            raise RuntimeError("performance worker requires an explicit PYTHONHASHSEED")
        mode = spec["mode"]
        if mode == "timing":
            workload = spec["workload"]
            case = workload["case"]
            world = create_world_for_case(
                case,
                seed=str(spec["seed"]),
                repository_root=spec["repository_root"],
            )
            _assert_declared_world_size(
                world,
                case=case,
                axis=str(workload["axis"]),
                scale_value=int(workload["scale_value"]),
            )
            observation = measure_turns(
                lambda: run_turn(
                    world,
                    randomize_order=bool(case.get("randomize_order", True)),
                    verbose=False,
                ),
                workload_id=str(workload["workload_id"]),
                scaling_axis=str(workload["axis"]),
                scale_value=int(workload["scale_value"]),
                repetition=int(spec["repetition"]),
                requested_turns=int(spec["measured_turns"]),
                region_count=len(world.regions),
                starting_faction_count=len(world.factions),
                active_faction_count=lambda: active_faction_count(world),
                warmup_turns=int(spec["warmup_turns"]),
            )
            result = observation.to_record()
        elif mode == "memory":
            case = spec["case"]
            world = create_world_for_case(
                case,
                seed=str(spec["seed"]),
                repository_root=spec["repository_root"],
            )
            _assert_declared_world_size(world, case=case)

            def counts() -> dict[str, int]:
                return {
                    "regions": len(world.regions),
                    "factions": len(world.factions),
                    "events": len(world.events),
                    "metrics": len(world.metrics),
                    "region_history": len(world.region_history),
                }

            observation = measure_memory_growth(
                lambda: run_turn(
                    world,
                    randomize_order=bool(case.get("randomize_order", True)),
                    verbose=False,
                ),
                workload_id=f"memory-repetition-{int(spec['repetition']):02d}",
                requested_turns=int(spec["turns"]),
                checkpoint_interval_turns=int(spec["sample_every_turns"]),
                growth_warmup_turns=int(spec["growth_warmup_turns"]),
                count_snapshot=counts,
            )
            result = observation.to_record()
            result["repetition"] = int(spec["repetition"])
        else:
            raise ValueError(f"unknown performance worker mode: {mode!r}")
    except Exception as exc:
        result = {
            "schema": PERFORMANCE_SUITE_SCHEMA,
            "suite_spec_sha256": spec.get("suite_spec_sha256"),
            "status": "failed",
            "failure_code": type(exc).__name__,
            "failure_message": str(exc),
            "traceback": traceback.format_exc(),
        }
    else:
        result["suite_spec_sha256"] = suite_spec_sha256
    write_canonical_json(output_dir / "worker-result.json", result)
    return 0 if result.get("status") == COMPLETED else 1


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    worker = subparsers.add_parser("worker")
    worker.add_argument("--spec", type=Path, required=True)
    worker.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "worker":
        return _worker(args.spec.resolve(), args.output_dir.resolve())
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
