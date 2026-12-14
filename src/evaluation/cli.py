# Plain language:
#     Expose the evaluation harness as a command-line tool.
#
# Technical role:
#     Parse suite and contract options and dispatch validation or an explicitly requested
#     evaluation.

"""Command-line entry point for Clashvergence's frozen evaluation contract."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
import argparse
import json
import os
import sys

from src.evaluation.artifacts import (
    canonical_json_sha256,
    collect_committed_file_identity,
    collect_repository_identity,
    commit_is_ancestor,
    sha256_file,
)
from src.evaluation.contract import DEFAULT_CONTRACT_PATH, LoadedContract, load_contract
from src.evaluation.run import EvaluationRun, RunIdentityError


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def _create_run(
    args: argparse.Namespace,
    *,
    measurement: str,
    config: Mapping[str, Any],
    committed_inputs: Mapping[str, Path | str] | None = None,
    require_run_of_record: bool = False,
) -> EvaluationRun:
    return EvaluationRun.create(
        repository_root=REPOSITORY_ROOT,
        measurement=measurement,
        config=config,
        contract_path=args.contract,
        output_root=args.output_root,
        run_id=args.run_id,
        allow_dirty_diagnostic=args.allow_dirty_diagnostic,
        committed_inputs=committed_inputs,
        require_run_of_record=require_run_of_record,
    )


@contextmanager
def _evaluation_run_lock(run: EvaluationRun):
    """Prevent concurrent processes from executing or resuming the same run."""

    path = run.directory.parent / f".{run.run_id}.execution.lock"
    handle = path.open("a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
            os.fsync(handle.fileno())
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RunIdentityError(
                f"evaluation run is already active: {run.directory}"
            ) from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def _finish_suite_run(
    run: EvaluationRun,
    *,
    raw_dir: Path,
    summary: Mapping[str, Any],
    status: str,
    failures: Sequence[Mapping[str, Any]],
    denominators: Mapping[str, Any],
    ceilings: Mapping[str, Any],
) -> int:
    run.seal(
        status=status,
        observations=[dict(summary)],
        failures=failures,
        denominators=denominators,
        ceilings=ceilings,
    )
    print(str(run.directory))
    return 0 if run.sealed_status in {"pass", "complete", "blocked"} else 1


def _run_guarded(
    run: EvaluationRun,
    raw_dir: Path,
    action: Callable[[], int],
    *,
    failure_denominators: Mapping[str, Any],
    failure_ceilings: Mapping[str, Any],
) -> int:
    try:
        return action()
    except KeyboardInterrupt:
        print(
            f"evaluation interrupted; retained unsealed at {run.directory}",
            file=sys.stderr,
        )
        return 130
    except BaseException as exc:
        run.publish_exception(
            exc,
            denominators=failure_denominators,
            ceilings=failure_ceilings,
        )
        print(f"evaluation failed; retained at {run.directory}: {exc}", file=sys.stderr)
        return 1


def command_validate(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    identity = collect_repository_identity(REPOSITORY_ROOT)
    implementation_base = str(contract.payload["implementation_base_commit"])
    base_is_ancestor = commit_is_ancestor(
        REPOSITORY_ROOT,
        ancestor=implementation_base,
        descendant=str(identity["commit"]),
    )
    identity["implementation_base_commit"] = implementation_base
    identity["implementation_base_relation"] = (
        "ancestor-or-equal" if base_is_ancestor else "unrelated"
    )
    contract_source = collect_committed_file_identity(
        REPOSITORY_ROOT,
        contract.path,
        commit=str(identity["commit"]),
    )
    identity["contract_source"] = contract_source
    payload = {
        "contract_id": contract.contract_id,
        "contract_path": str(contract.path),
        "contract_sha256": contract.sha256,
        "repository": identity,
        "run_of_record_eligible": (
            identity["working_tree"] == "clean"
            and base_is_ancestor
            and bool(contract_source["byte_identical_to_commit"])
        ),
        "seed_list": list(contract.seed_list),
        "out_of_scope": contract.payload["out_of_scope"],
    }
    print(json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True))
    return 0


def command_determinism(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    settings = dict(contract.payload["determinism"])
    run_config = {"determinism": settings, "seed_list": list(contract.seed_list)}
    run = _create_run(args, measurement="determinism", config=run_config)
    raw_dir = run.directory / "raw"

    def action() -> int:
        run.pre_measurement_execution()
        from src.evaluation.determinism import run_determinism_suite

        summary = run_determinism_suite(
            cases=settings["configs"],
            seed_list=contract.seed_list,
            output_dir=raw_dir,
            python_hash_seeds=settings["python_hash_seeds"],
            artifact_names=settings["artifacts"],
            commit_hash=run.repository_identity["commit"],
            config_hash=run.config_sha256,
            python_executable=sys.executable,
        )
        status = "pass" if summary["status"] == "passed" else "fail"
        failures = [] if status == "pass" else [{"type": "byte-mismatch", "summary": summary}]
        return _finish_suite_run(
            run,
            raw_dir=raw_dir,
            summary=summary,
            status=status,
            failures=failures,
            denominators={
                "declared_seeds": summary["counts"]["declared_seeds"],
                "declared_artifact_comparisons": summary["counts"]["declared_artifact_comparisons"],
            },
            ceilings={"byte_difference_tolerance": None},
        )

    comparisons_per_case = (
        (int(settings["replicas_per_case"]) - 1) + 1
    ) * len(settings["artifacts"])
    return _run_guarded(
        run,
        raw_dir,
        action,
        failure_denominators={
            "declared_seeds": len(contract.seed_list),
            "declared_configs": len(settings["configs"]),
            "declared_artifact_comparisons": (
                len(contract.seed_list) * len(settings["configs"]) * comparisons_per_case
            ),
            "completed_artifact_comparisons": None,
        },
        failure_ceilings={"byte_difference_tolerance": None},
    )


def command_conservation(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    settings = dict(contract.payload["invariants"])
    run_config = {
        "invariants": settings,
        "seed_list": list(contract.seed_list),
        "execution": {"max_parallel_workers": int(args.max_workers)},
    }
    if args.resume:
        if not args.run_id:
            raise RunIdentityError("conservation --resume requires --run-id")
        run = EvaluationRun.reopen(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config=run_config,
            contract_path=args.contract,
            output_root=args.output_root,
            run_id=args.run_id,
        )
    else:
        run = _create_run(args, measurement="conservation", config=run_config)
    raw_dir = run.directory / "raw"

    def action() -> int:
        run.pre_measurement_execution()
        from src.evaluation.conservation import run_conservation_suite

        summary = run_conservation_suite(
            cases=settings["configs"],
            seed_list=contract.seed_list,
            output_dir=raw_dir,
            repository_root=REPOSITORY_ROOT,
            python_executable=sys.executable,
            python_hash_seed=settings["python_hash_seed"],
            resume=bool(args.resume),
            max_parallel_workers=int(args.max_workers),
            before_worker_launch=run.pre_measurement_execution,
        )
        status = (
            "pass"
            if summary["status"] == "pass"
            else "invalid"
            if summary["status"] == "invalid"
            else "fail"
        )
        return _finish_suite_run(
            run,
            raw_dir=raw_dir,
            summary=summary,
            status=status,
            failures=summary["failures"],
            denominators={
                "scheduled_audited_turns": summary["scheduled_audited_turns"],
                "completed_audited_turns": summary["completed_audited_turns"],
                "violation_occurrences": summary["violation_count"],
            },
            ceilings={"residual_tolerance": 0},
        )

    with _evaluation_run_lock(run):
        if run.has_unmanifested_result:
            run.finalize_unmanifested_result()
            print(str(run.directory))
            return 0 if run.sealed_status in {"pass", "complete", "blocked"} else 1
        return _run_guarded(
            run,
            raw_dir,
            action,
            failure_denominators={
                "scheduled_audited_turns": settings[
                    "declared_executed_turn_denominator"
                ],
                "completed_audited_turns": None,
                "violation_occurrences": None,
            },
            failure_ceilings={"residual_tolerance": 0},
        )


def command_performance(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    settings = dict(contract.payload["performance"])
    run = _create_run(args, measurement="performance", config=settings)
    raw_dir = run.directory / "raw"

    def action() -> int:
        run.pre_measurement_execution()
        from src.evaluation.performance_suite import run_performance_suite

        summary = run_performance_suite(
            config=settings,
            output_dir=raw_dir,
            repository_root=REPOSITORY_ROOT,
            python_executable=sys.executable,
        )
        status = "complete" if summary["status"] == "complete" else "fail"
        return _finish_suite_run(
            run,
            raw_dir=raw_dir,
            summary=summary,
            status=status,
            failures=summary["failures"],
            denominators={
                "expected_timing_observations": summary["expected_timing_observation_count"],
                "observed_timing_observations": summary["timing_observation_count"],
                "memory_process_repetitions": settings["memory"]["process_repetitions"],
            },
            ceilings={"runtime_acceptance": None, "memory_acceptance": None},
        )

    timing_cells = len(settings["map_scaling_axis"]["region_counts"]) + len(
        settings["faction_scaling_axis"]["faction_counts"]
    )
    return _run_guarded(
        run,
        raw_dir,
        action,
        failure_denominators={
            "expected_timing_observations": (
                timing_cells * settings["repetitions_per_cell"]
            ),
            "observed_timing_observations": None,
            "measured_turns_per_observation": settings["turns_per_repetition"],
            "memory_process_repetitions": settings["memory"]["process_repetitions"],
        },
        failure_ceilings={"runtime_acceptance": None, "memory_acceptance": None},
    )


def _read_json_object(path: Path, *, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object: {path}")
    return value


def _narrative_cases(
    contract: LoadedContract,
    source: Path,
    *,
    allow_diagnostic_source: bool,
) -> list[dict[str, Any]]:
    source = source.resolve()
    required_source_files = {
        name: source / name
        for name in (
            "materialized-contract.json",
            "config.json",
            "result.json",
            "artifact-manifest.json",
        )
    }
    missing = [name for name, path in required_source_files.items() if not path.is_file()]
    if missing:
        raise ValueError(
            "--conservation-run must be a sealed evaluation run directory; missing "
            + ", ".join(missing)
        )
    materialized = _read_json_object(
        required_source_files["materialized-contract.json"],
        label="source materialized contract",
    )
    source_config = _read_json_object(
        required_source_files["config.json"], label="source config"
    )
    source_result = _read_json_object(
        required_source_files["result.json"], label="source result"
    )
    source_manifest = _read_json_object(
        required_source_files["artifact-manifest.json"], label="source artifact manifest"
    )
    artifact_rows = source_manifest.get("artifacts")
    if not isinstance(artifact_rows, list):
        raise ValueError("source artifact manifest has no artifact list")
    manifest_artifacts: dict[str, dict[str, Any]] = {}
    for row in artifact_rows:
        if not isinstance(row, dict) or not row.get("path"):
            raise ValueError("source artifact manifest contains an invalid artifact row")
        relative_path = str(row["path"])
        if relative_path in manifest_artifacts:
            raise ValueError(
                f"source artifact manifest contains duplicate path: {relative_path}"
            )
        manifest_artifacts[relative_path] = row

    # Trust the source identity documents only after their exact sealed bytes
    # have been checked. The manifest cannot hash itself, but all documents
    # whose claims select the narrative inputs are normal manifested artifacts.
    for name in ("materialized-contract.json", "config.json", "result.json"):
        artifact_path = required_source_files[name]
        manifest_row = manifest_artifacts.get(name)
        if (
            manifest_row is None
            or manifest_row.get("sha256") != sha256_file(artifact_path)
            or manifest_row.get("bytes") != artifact_path.stat().st_size
        ):
            raise ValueError(f"source artifact hash or byte count mismatch: {name}")

    if materialized.get("schema") != "clashvergence.materialized_contract/1":
        raise ValueError("source materialized contract has an unsupported schema")
    if source_result.get("schema") != "clashvergence.evaluation_result/1":
        raise ValueError("source conservation result has an unsupported schema")
    if source_manifest.get("schema") != "clashvergence.run_manifest/1":
        raise ValueError("source artifact manifest has an unsupported schema")
    if (
        materialized.get("contract_sha256") != contract.sha256
        or materialized.get("contract") != contract.payload
        or source_result.get("contract_sha256") != contract.sha256
        or source_manifest.get("contract_sha256") != contract.sha256
    ):
        raise ValueError("source conservation run does not match the active frozen contract")
    materialized_run = materialized.get("run")
    materialized_repository = materialized.get("repository")
    manifest_repository = source_manifest.get("repository")
    if not isinstance(materialized_run, dict):
        raise ValueError("source materialized contract has no run identity")
    if not isinstance(materialized_repository, dict) or not isinstance(
        manifest_repository, dict
    ):
        raise ValueError("source run has no repository identity")
    if materialized_repository != manifest_repository:
        raise ValueError(
            "source materialized contract and manifest disagree on repository identity"
        )
    source_commit = materialized_repository.get("commit")
    if (
        not isinstance(source_commit, str)
        or len(source_commit) != 40
        or any(character not in "0123456789abcdef" for character in source_commit)
    ):
        raise ValueError("source run has no valid producing commit")
    if materialized_run.get("run_id") != source_manifest.get("run_id"):
        raise ValueError("source materialized contract and manifest disagree on run_id")
    if (
        materialized_run.get("measurement") != "conservation"
        or source_result.get("measurement") != "conservation"
    ):
        raise ValueError("source run is not a conservation measurement")
    source_record_kind = source_result.get("record_kind")
    if (
        source_record_kind not in {"run-of-record", "dirty-diagnostic"}
        or materialized_run.get("record_kind") != source_record_kind
    ):
        raise ValueError("source result and materialized contract disagree on record kind")
    eligibility = materialized_repository.get("run_of_record_eligibility")
    if not isinstance(eligibility, dict) or not isinstance(
        eligibility.get("eligible"), bool
    ):
        raise ValueError("source manifest repository has no run-of-record eligibility")
    manifest_record_kind = (
        "run-of-record" if eligibility["eligible"] else "dirty-diagnostic"
    )
    if source_record_kind != manifest_record_kind:
        raise ValueError("source record kind disagrees with manifest repository eligibility")
    if source_result.get("status") == "invalid":
        raise ValueError("an invalid conservation run cannot provide narrative cases")
    live_enabled = contract.payload["narrative"].get("live_enabled") is True
    if source_record_kind != "run-of-record" and (
        live_enabled or not allow_diagnostic_source
    ):
        raise ValueError(
            "a run-of-record narrative requires a run-of-record conservation source"
        )
    source_config_hash = canonical_json_sha256(source_config)
    if (
        source_result.get("config_sha256") != source_config_hash
        or materialized_run.get("config_sha256") != source_config_hash
    ):
        raise ValueError("source conservation config hash does not match config.json")
    if source_manifest.get("status") != source_result.get("status"):
        raise ValueError("source manifest and result disagree on terminal status")

    raw = source / "raw"
    if not raw.is_dir():
        raise ValueError("source conservation run has no raw artifact directory")
    invariant_cases = list(contract.payload["invariants"]["configs"])
    static_indexes = [
        index
        for index, case in enumerate(invariant_cases, start=1)
        if case.get("id") == "static-long-run"
    ]
    if len(static_indexes) != 1:
        raise ValueError("contract must declare exactly one static-long-run source case")
    static_case_index = static_indexes[0]
    static_case = invariant_cases[static_case_index - 1]
    cases = []
    for seed_index, seed in enumerate(contract.seed_list, start=1):
        case_dir = raw / f"case-{static_case_index:02d}-seed-{seed_index:03d}"
        input_path = case_dir / "interpretive_narrative_input.json"
        worker_result_path = case_dir / "worker-result.json"
        if not input_path.is_file():
            raise FileNotFoundError(
                f"missing completed static conservation input for seed {seed}: {input_path}"
            )
        worker_result = _read_json_object(
            worker_result_path,
            label=f"source worker result for {seed}",
        )
        if (
            worker_result.get("case_id") != static_case["id"]
            or worker_result.get("seed") != seed
            or int(worker_result.get("scheduled_turns", -1)) != int(static_case["turns"])
            or int(worker_result.get("completed_audited_turns", -1))
            != int(static_case["turns"])
            or worker_result.get("failure") is not None
        ):
            raise ValueError(
                f"source worker identity or completed-turn denominator is invalid for {seed}"
            )
        for artifact_path in (input_path, worker_result_path):
            relative = artifact_path.relative_to(source).as_posix()
            manifest_row = manifest_artifacts.get(relative)
            if (
                manifest_row is None
                or manifest_row.get("sha256") != sha256_file(artifact_path)
                or manifest_row.get("bytes") != artifact_path.stat().st_size
            ):
                raise ValueError(f"source artifact hash or byte count mismatch: {relative}")
        cases.append(
            {
                "case_id": "static-long-run",
                "seed": seed,
                "input_path": str(input_path),
            }
        )
    return cases


def command_narrative(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    settings = dict(contract.payload["narrative"])
    settings["model"] = args.model
    pricing_path = Path(settings["pricing_manifest"])
    if not pricing_path.is_absolute():
        pricing_path = REPOSITORY_ROOT / pricing_path
    cases = _narrative_cases(
        contract,
        args.conservation_run,
        allow_diagnostic_source=args.allow_dirty_diagnostic,
    )
    run_config = {"narrative": settings, "cases": cases}
    run = _create_run(
        args,
        measurement="narrative-accounting",
        config=run_config,
        committed_inputs={"narrative-pricing-manifest": pricing_path},
        require_run_of_record=settings.get("live_enabled") is True,
    )
    raw_dir = run.directory / "raw"

    def action() -> int:
        run.pre_measurement_execution()
        from src.evaluation.narrative_suite import run_narrative_accounting_suite

        summary = run_narrative_accounting_suite(
            cases=cases,
            settings=settings,
            pricing_manifest_path=pricing_path,
            output_dir=raw_dir,
            pre_external_side_effect=run.pre_external_side_effect,
        )
        status = str(summary["status"])
        failures = (
            []
            if status in {"complete", "blocked"}
            else [{"type": "narrative-operation-failure", "summary": summary}]
        )
        return _finish_suite_run(
            run,
            raw_dir=raw_dir,
            summary=summary,
            status=status,
            failures=failures,
            denominators={
                "planned_attempts": summary["planned_attempts"],
                "attempted_operations": summary["attempted_operations"],
            },
            ceilings={"authorized_spend_usd": summary.get("authorized_spend_usd")},
        )

    return _run_guarded(
        run,
        raw_dir,
        action,
        failure_denominators={
            "planned_attempts": len(cases) * int(settings["calls_per_case"]),
            "attempted_operations": None,
        },
        failure_ceilings={
            "authorized_spend_usd": None,
            "pricing_manifest": settings["pricing_manifest"],
            "availability": "not-materialized-due-terminal-exception",
        },
    )


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--run-id")
    parser.add_argument("--output-root", type=Path)
    parser.add_argument(
        "--allow-dirty-diagnostic",
        action="store_true",
        help=(
            "allow a dirty tree or uncommitted input, permanently labeling the result "
            "as not a run of record"
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT_PATH)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate and hash the frozen contract")
    validate.set_defaults(handler=command_validate)
    for name, handler in (
        ("determinism", command_determinism),
        ("performance", command_performance),
    ):
        child = subparsers.add_parser(name)
        _add_run_arguments(child)
        child.set_defaults(handler=handler)
    conservation = subparsers.add_parser("conservation")
    _add_run_arguments(conservation)
    conservation.add_argument(
        "--resume",
        action="store_true",
        help="continue an existing unsealed run without retrying attempted workers",
    )
    conservation.add_argument(
        "--max-workers",
        type=_positive_int,
        default=1,
        help="fixed number of independent conservation workers (recorded in config)",
    )
    conservation.set_defaults(handler=command_conservation)
    narrative = subparsers.add_parser("narrative")
    _add_run_arguments(narrative)
    narrative.add_argument("--conservation-run", type=Path, required=True)
    narrative.add_argument("--model", required=True)
    narrative.set_defaults(handler=command_narrative)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except RunIdentityError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
