# Plain language:
#     Check resource and population accounting over complete runs.
#
# Technical role:
#     Launch isolated workers, reconcile per-turn journals and publish conservation
#     results.

"""Process-isolated runner for exact conservation-invariant audits."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from uuid import uuid4
import argparse
import json
import os
import subprocess
import sys
import traceback

from src.evaluation.artifacts import (
    canonical_json_bytes,
    canonical_json_sha256,
    sha256_file,
)


CONSERVATION_SCHEMA = "clashvergence.conservation_suite/1"
CONSERVATION_RESUME_SCHEMA = "clashvergence.conservation_resume/1"
CONSERVATION_ATTEMPT_SCHEMA = "clashvergence.conservation_worker_attempt/1"
CONSERVATION_EXIT_SCHEMA = "clashvergence.conservation_worker_exit/1"
REQUIRED_INVARIANT_IDS = frozenset(
    {
        "population-ledger",
        "territory-partition",
        "resource-endowment-integrity",
        "local-food-ledger",
        "faction-stockpile-ledger",
        "trade-pairing",
        "treasury-ledger",
    }
)
REQUIRED_VIOLATION_FIELDS = frozenset(
    {
        "seed",
        "config_id",
        "turn",
        "phase",
        "invariant_id",
        "faction",
        "region_id",
        "resource_type",
        "opening",
        "postings",
        "closing",
        "residual",
    }
)


def _require_suite_spec_sha256(spec: Mapping[str, Any]) -> str:
    digest = spec.get("suite_spec_sha256")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        raise ValueError("worker spec requires a lowercase hexadecimal suite_spec_sha256")
    return digest


def _write_canonical_jsonl(
    path: Path | str,
    rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Publish canonical JSONL atomically without duplicating it in memory."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"canonical JSONL destination already exists: {destination}")

    staging = destination.with_name(f"{destination.name}.partial")
    handle = staging.open("xb")
    digest = sha256()
    byte_count = 0
    try:
        with handle:
            for row in rows:
                encoded = canonical_json_bytes(row)
                handle.write(encoded)
                digest.update(encoded)
                byte_count += len(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(staging, destination)
        try:
            staging.unlink()
        except OSError:
            pass
    except BaseException:
        raise
    return {"bytes": byte_count, "sha256": digest.hexdigest()}


def _canonical_jsonl_matches(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
) -> bool:
    try:
        with path.open("rb") as handle:
            for row in rows:
                if handle.readline() != canonical_json_bytes(row):
                    return False
            return handle.read(1) == b""
    except OSError:
        return False


def _write_exclusive_bytes(path: Path, value: bytes, *, durable: bool = True) -> None:
    """Publish a small append-only artifact without an overwrite path."""

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"append-only artifact already exists: {path}")
    staging = path.with_name(f".{path.name}.{uuid4().hex}.partial")
    with staging.open("xb") as handle:
        handle.write(value)
        handle.flush()
        if durable:
            os.fsync(handle.fileno())
    os.link(staging, path)
    try:
        staging.unlink()
    except OSError:
        pass


def _write_exclusive_json(
    path: Path,
    value: Mapping[str, Any],
    *,
    durable: bool = True,
) -> None:
    _write_exclusive_bytes(path, canonical_json_bytes(value), durable=durable)


def _record_resume_event(destination: Path, suite_spec_sha256: str) -> None:
    existing = sorted(destination.glob("resume-event-*.json"))
    expected_names = [
        f"resume-event-{index:03d}.json"
        for index in range(1, len(existing) + 1)
    ]
    if [path.name for path in existing] != expected_names:
        raise ValueError("conservation resume-event sequence is not contiguous")
    for index, path in enumerate(existing, start=1):
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"conservation resume event is unreadable: {path.name}") from exc
        if (
            not isinstance(event, dict)
            or path.read_bytes() != canonical_json_bytes(event)
            or event.get("schema") != CONSERVATION_RESUME_SCHEMA
            or event.get("resume_attempt") != index
            or event.get("suite_spec_sha256") != suite_spec_sha256
        ):
            raise ValueError(f"conservation resume event is invalid: {path.name}")

    completed_workers: list[str] = []
    spec_only_workers: list[str] = []
    other_incomplete_workers: list[str] = []
    for case_dir in sorted(destination.glob("case-*-seed-*")):
        if not case_dir.is_dir():
            continue
        names = sorted(path.name for path in case_dir.iterdir())
        if "worker-result.json" in names:
            completed_workers.append(case_dir.name)
        elif names == ["worker-spec.json"]:
            spec_only_workers.append(case_dir.name)
        else:
            other_incomplete_workers.append(case_dir.name)

    event = {
        "schema": CONSERVATION_RESUME_SCHEMA,
        "resume_attempt": len(existing) + 1,
        "resumed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "suite_spec_sha256": suite_spec_sha256,
        "completed_worker_labels": completed_workers,
        "never_started_worker_labels": spec_only_workers,
        "other_incomplete_worker_labels": other_incomplete_workers,
        "policy": (
            "completed and attempted workers are immutable; only a worker directory "
            "containing exactly its frozen worker-spec.json may receive its first launch"
        ),
    }
    path = destination / f"resume-event-{len(existing) + 1:03d}.json"
    _write_exclusive_json(path, event, durable=True)


def _launch_worker(
    *,
    executable: str,
    root: Path,
    case_dir: Path,
    spec_path: Path,
    python_hash_seed: str,
) -> None:
    """Execute one already-marked worker attempt and retain its process outcome."""

    command = [
        executable,
        "-m",
        "src.evaluation.conservation",
        "worker",
        "--spec",
        str(spec_path),
        "--output-dir",
        str(case_dir),
    ]
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = str(python_hash_seed)
    # AI naming must remain off even when .env.local contains a key.
    env["CLASHVERGENCE_ENABLE_AI_FACTION_NAMING"] = "0"
    try:
        completed = subprocess.run(
            command,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
        )
    except Exception as exc:
        _write_exclusive_json(
            case_dir / "worker-launch-error.json",
            {
                "schema": CONSERVATION_EXIT_SCHEMA,
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(),
            },
        )
        return

    _write_exclusive_bytes(
        case_dir / "worker.stdout.txt",
        completed.stdout.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"),
    )
    _write_exclusive_bytes(
        case_dir / "worker.stderr.txt",
        completed.stderr.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"),
    )
    _write_exclusive_json(
        case_dir / "worker-exit.json",
        {
            "schema": CONSERVATION_EXIT_SCHEMA,
            "returncode": int(completed.returncode),
        },
    )


def run_conservation_suite(
    *,
    cases: Iterable[Mapping[str, Any]],
    seed_list: Sequence[str],
    output_dir: Path | str,
    repository_root: Path | str,
    python_executable: Path | str | None = None,
    python_hash_seed: str = "0",
    resume: bool = False,
    max_parallel_workers: int = 1,
    before_worker_launch: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Audit every frozen `(case, seed)` once and retain all outcomes.

    The official CLI holds the cross-process run lock around this function;
    direct callers must provide equivalent serialization.
    """

    normalized_cases = [dict(case) for case in cases]
    normalized_seeds = [str(seed) for seed in seed_list]
    if not normalized_cases or not normalized_seeds:
        raise ValueError("conservation suite requires at least one case and seed")
    if len(normalized_seeds) != len(set(normalized_seeds)):
        raise ValueError("conservation seed list contains duplicates")
    for index, case in enumerate(normalized_cases):
        if not str(case.get("id") or ""):
            raise ValueError(f"conservation case {index} has no id")
        if int(case.get("turns", 0)) <= 0:
            raise ValueError(f"conservation case {case['id']!r} has no turns")
    concurrency = int(max_parallel_workers)
    if concurrency <= 0:
        raise ValueError("max_parallel_workers must be a positive integer")
    if resume and before_worker_launch is None:
        raise ValueError("conservation resume requires a provenance revalidation callback")

    destination = Path(output_dir).resolve()
    root = Path(repository_root).resolve()
    executable = str(Path(python_executable or sys.executable).resolve())
    suite_spec = {
        "schema": CONSERVATION_SCHEMA,
        "cases": normalized_cases,
        "seed_list": normalized_seeds,
        "python_hash_seed": str(python_hash_seed),
        "max_parallel_workers": concurrency,
    }
    suite_spec["suite_spec_sha256"] = canonical_json_sha256(suite_spec)
    suite_spec_path = destination / "suite-spec.json"
    if resume:
        if not destination.is_dir():
            raise FileNotFoundError(
                f"conservation resume directory does not exist: {destination}"
            )
        if not suite_spec_path.is_file() or suite_spec_path.read_bytes() != (
            canonical_json_bytes(suite_spec)
        ):
            raise ValueError("existing conservation suite-spec does not match")
    else:
        if destination.exists() and any(destination.iterdir()):
            raise FileExistsError(
                f"conservation output directory is not empty: {destination}"
            )
        destination.mkdir(parents=True, exist_ok=True)
        _write_exclusive_json(suite_spec_path, suite_spec, durable=True)

    cells: list[dict[str, Any]] = []
    declared_labels: set[str] = set()
    for case_index, case in enumerate(normalized_cases, start=1):
        for seed_index, seed in enumerate(normalized_seeds, start=1):
            label = f"case-{case_index:02d}-seed-{seed_index:03d}"
            declared_labels.add(label)
            case_dir = destination / label
            spec = {
                "schema": CONSERVATION_SCHEMA,
                "suite_spec_sha256": suite_spec["suite_spec_sha256"],
                "repository_root": str(root),
                "case": case,
                "seed": seed,
            }
            spec_path = case_dir / "worker-spec.json"
            state = "absent"
            if case_dir.exists():
                if not case_dir.is_dir():
                    raise ValueError(f"conservation worker path is not a directory: {label}")
                if not spec_path.is_file() or spec_path.read_bytes() != canonical_json_bytes(
                    spec
                ):
                    raise ValueError(
                        f"existing conservation worker spec does not match: {label}"
                    )
                existing_names = sorted(path.name for path in case_dir.iterdir())
                if (case_dir / "worker-result.json").is_file():
                    state = "terminal-result"
                elif existing_names == ["worker-spec.json"]:
                    state = "never-started"
                else:
                    state = "attempted-incomplete"
            cells.append(
                {
                    "label": label,
                    "case": case,
                    "seed": seed,
                    "case_dir": case_dir,
                    "spec": spec,
                    "spec_path": spec_path,
                    "state": state,
                }
            )

    extra_labels = sorted(
        path.name
        for path in destination.glob("case-*-seed-*")
        if path.name not in declared_labels
    )
    if extra_labels:
        raise ValueError(
            f"conservation output contains undeclared worker directories: {extra_labels}"
        )

    summary_path = destination / "summary.json"
    scheduled_turns = sum(int(case["turns"]) for case in normalized_cases) * len(
        normalized_seeds
    )
    published_summary: dict[str, Any] | None = None
    if resume and summary_path.exists():
        try:
            existing_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("existing conservation summary is unreadable") from exc
        expected_pairs = [
            (str(cell["case"]["id"]), str(cell["seed"])) for cell in cells
        ]
        observations = (
            existing_summary.get("observations")
            if isinstance(existing_summary, dict)
            else None
        )
        observed_pairs = (
            [(str(item.get("case_id")), str(item.get("seed"))) for item in observations]
            if isinstance(observations, list)
            and all(isinstance(item, dict) for item in observations)
            else None
        )
        if (
            not isinstance(existing_summary, dict)
            or summary_path.read_bytes() != canonical_json_bytes(existing_summary)
            or existing_summary.get("schema") != CONSERVATION_SCHEMA
            or existing_summary.get("suite_spec_sha256")
            != suite_spec["suite_spec_sha256"]
            or existing_summary.get("scheduled_audited_turns") != scheduled_turns
            or observed_pairs != expected_pairs
            or any(cell["state"] in {"absent", "never-started"} for cell in cells)
        ):
            raise ValueError("existing conservation summary is inconsistent")
        published_summary = existing_summary

    if resume and published_summary is None:
        _record_resume_event(destination, suite_spec["suite_spec_sha256"])

    launch_cells = [
        cell for cell in cells if cell["state"] in {"absent", "never-started"}
    ]
    pending = iter(launch_cells)
    running: dict[Future[None], dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        exhausted = False
        while running or not exhausted:
            while len(running) < concurrency and not exhausted:
                try:
                    cell = next(pending)
                except StopIteration:
                    exhausted = True
                    break
                case_dir = cell["case_dir"]
                spec_path = cell["spec_path"]
                if cell["state"] == "absent":
                    case_dir.mkdir()
                    _write_exclusive_json(spec_path, cell["spec"], durable=True)
                if before_worker_launch is not None:
                    before_worker_launch()
                command = [
                    executable,
                    "-m",
                    "src.evaluation.conservation",
                    "worker",
                    "--spec",
                    str(spec_path),
                    "--output-dir",
                    str(case_dir),
                ]
                _write_exclusive_json(
                    case_dir / "worker-attempt.json",
                    {
                        "schema": CONSERVATION_ATTEMPT_SCHEMA,
                        "suite_spec_sha256": suite_spec["suite_spec_sha256"],
                        "label": cell["label"],
                        "case_id": cell["case"]["id"],
                        "seed": cell["seed"],
                        "command": command,
                        "python_hash_seed": str(python_hash_seed),
                        "attempt_reserved_at_utc": datetime.now(timezone.utc)
                        .isoformat()
                        .replace("+00:00", "Z"),
                    },
                    durable=True,
                )
                future = executor.submit(
                    _launch_worker,
                    executable=executable,
                    root=root,
                    case_dir=case_dir,
                    spec_path=spec_path,
                    python_hash_seed=str(python_hash_seed),
                )
                running[future] = cell
            if running:
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    running.pop(future)
                    future.result()

    observations: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    occurrence_counts: Counter[str] = Counter()
    completed_turns = 0
    for cell in cells:
            case = cell["case"]
            seed = cell["seed"]
            label = cell["label"]
            case_dir = cell["case_dir"]
            result_path = case_dir / "worker-result.json"
            if not result_path.is_file():
                returncode = None
                exit_path = case_dir / "worker-exit.json"
                if exit_path.is_file():
                    try:
                        exit_record = json.loads(exit_path.read_text(encoding="utf-8"))
                        returncode = exit_record.get("returncode")
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                        pass
                failure = {
                    "case_id": case["id"],
                    "seed": seed,
                    "type": "missing-audit-data",
                    "returncode": returncode,
                    "result_artifact_present": False,
                    "worker_artifacts": sorted(path.name for path in case_dir.iterdir()),
                }
                failures.append(failure)
                observations.append(
                    {**failure, "status": "invalid", "completed_audited_turns": 0}
                )
                continue
            try:
                decoded_result = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                decoded_result = None
            if not isinstance(decoded_result, dict):
                failure = {
                    "case_id": case["id"],
                    "seed": seed,
                    "type": "malformed-worker-result",
                    "result_artifact_present": True,
                }
                failures.append(failure)
                observations.append(
                    {**failure, "status": "invalid", "completed_audited_turns": 0}
                )
                continue
            result = dict(decoded_result)
            violation_rows = result.get("violations")
            violations_valid = (
                isinstance(violation_rows, list)
                and all(
                    isinstance(row, Mapping)
                    and REQUIRED_VIOLATION_FIELDS.issubset(row)
                    and row.get("seed") == seed
                    and row.get("config_id") == case["id"]
                    for row in violation_rows
                )
            )
            audit_artifacts_present = all(
                (case_dir / name).is_file()
                for name in ("audit-postings.jsonl", "violations.jsonl")
            )
            audit_artifact_identity = result.get("audit_artifacts")
            audit_artifact_identity_valid = (
                isinstance(audit_artifact_identity, Mapping)
                and set(audit_artifact_identity)
                == {"audit-postings.jsonl", "violations.jsonl"}
            )
            if audit_artifact_identity_valid:
                try:
                    for name in ("audit-postings.jsonl", "violations.jsonl"):
                        row = audit_artifact_identity[name]
                        path = case_dir / name
                        if (
                            not isinstance(row, Mapping)
                            or row.get("bytes") != path.stat().st_size
                            or row.get("sha256") != sha256_file(path)
                        ):
                            audit_artifact_identity_valid = False
                            break
                except OSError:
                    audit_artifact_identity_valid = False
            by_invariant = result.get("by_invariant")
            result_invariant_ids = (
                set(by_invariant) if isinstance(by_invariant, dict) else set()
            )
            invariant_counts: dict[str, int] = {}
            invariant_rows_valid = isinstance(by_invariant, dict)
            if isinstance(by_invariant, dict):
                try:
                    for invariant_id, item in by_invariant.items():
                        if not isinstance(item, Mapping):
                            raise TypeError("invariant summary row is not an object")
                        count = int(item.get("violation_count", 0))
                        if count < 0:
                            raise ValueError("negative violation count")
                        invariant_counts[str(invariant_id)] = count
                except (TypeError, ValueError, OverflowError):
                    invariant_rows_valid = False
                    invariant_counts = {}
            result_status = result.get("status")
            try:
                completed_for_case = int(result.get("completed_audited_turns", 0))
            except (TypeError, ValueError):
                completed_for_case = -1
            result_is_complete_audit_record = (
                result_status in {"pass", "fail", "invalid"}
                and audit_artifacts_present
                and audit_artifact_identity_valid
                and violations_valid
                and invariant_rows_valid
                and REQUIRED_INVARIANT_IDS.issubset(result_invariant_ids)
                and result.get("suite_spec_sha256") == suite_spec["suite_spec_sha256"]
                and result.get("case_id") == case["id"]
                and result.get("seed") == seed
                and result.get("scheduled_turns") == int(case["turns"])
                and 0 <= completed_for_case <= int(case["turns"])
                and not (
                    result_status == "pass"
                    and completed_for_case != int(case["turns"])
                )
                and result.get("violation_count") == len(violation_rows)
                and sum(invariant_counts.values()) == len(violation_rows)
                and _canonical_jsonl_matches(
                    case_dir / "violations.jsonl", violation_rows
                )
            )
            if not result_is_complete_audit_record:
                result["status"] = "invalid"
                result["invalid_reason"] = "missing-or-inconsistent-audit-data"
                if not 0 <= completed_for_case <= int(case["turns"]):
                    completed_for_case = 0
            observations.append(result)
            completed_turns += completed_for_case
            for invariant_id, count in invariant_counts.items():
                occurrence_counts[invariant_id] += count
            if result.get("status") != "pass":
                failures.append(
                    {
                        "case_id": case["id"],
                        "seed": seed,
                        "type": "conservation-outcome",
                        "status": result.get("status"),
                        "violation_count": result.get("violation_count"),
                        "failure": result.get("failure"),
                    }
                )

    total_occurrences = sum(occurrence_counts.values())
    any_invalid = any(item.get("status") == "invalid" for item in observations)
    summary = {
        "schema": CONSERVATION_SCHEMA,
        "status": (
            "invalid"
            if any_invalid
            else "pass"
            if not failures and total_occurrences == 0
            else "fail"
        ),
        "suite_spec_sha256": suite_spec["suite_spec_sha256"],
        "scheduled_audited_turns": scheduled_turns,
        "completed_audited_turns": completed_turns,
        "violation_count": total_occurrences,
        "violations_per_1000_turns": (
            (1000.0 * total_occurrences / completed_turns) if completed_turns else None
        ),
        "violation_rate_numerator": total_occurrences,
        "violation_rate_denominator_completed_audited_turns": completed_turns,
        "by_invariant": {
            invariant_id: {
                "violation_count": occurrence_counts.get(invariant_id, 0),
                "completed_audited_turns": completed_turns,
                "violations_per_1000_turns": (
                    (
                        1000.0 * occurrence_counts.get(invariant_id, 0) / completed_turns
                    )
                    if completed_turns
                    else None
                ),
            }
            for invariant_id in sorted(REQUIRED_INVARIANT_IDS | set(occurrence_counts))
        },
        "observations": observations,
        "failures": failures,
    }
    if published_summary is not None:
        if summary_path.read_bytes() != canonical_json_bytes(summary):
            raise ValueError(
                "existing conservation summary does not match worker artifacts"
            )
        _record_resume_event(destination, suite_spec["suite_spec_sha256"])
        return published_summary
    _write_exclusive_json(summary_path, summary)
    return summary


def _worker(spec_path: Path, output_dir: Path) -> int:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    case = dict(spec["case"])
    seed = str(spec["seed"])
    result: dict[str, Any]
    auditor = None
    try:
        suite_spec_sha256 = _require_suite_spec_sha256(spec)
        from src.evaluation.audit import ConservationAuditor
        from src.evaluation.workloads import create_world_for_case
        from src.core.simulation import run_turn

        world = create_world_for_case(
            case,
            seed=seed,
            repository_root=spec["repository_root"],
        )
        auditor = ConservationAuditor(seed=seed, config=str(case["id"]))
        failure = None

        def posting_rows() -> Iterable[Mapping[str, Any]]:
            nonlocal failure
            for _ in range(int(case["turns"])):
                try:
                    with auditor.turn(world):
                        run_turn(
                            world,
                            randomize_order=bool(case.get("randomize_order", True)),
                            verbose=False,
                        )
                except Exception as exc:
                    failure = {
                        "type": type(exc).__name__,
                        "message": str(exc),
                        "turn": int(world.turn),
                        "traceback": traceback.format_exc(),
                    }
                    break
                for posting in auditor.completed_journal():
                    yield posting.to_dict()
                # The generator resumes here only after the final row above was
                # successfully written to the private JSONL staging file.
                auditor.discard_completed_journal()

        postings_path = output_dir / "audit-postings.jsonl"
        postings_identity = _write_canonical_jsonl(postings_path, posting_rows())
        result = auditor.summary()
        result.update(
            {
                "schema": CONSERVATION_SCHEMA,
                "suite_spec_sha256": suite_spec_sha256,
                "case_id": case["id"],
                "seed": seed,
                "scheduled_turns": int(case["turns"]),
                "status": (
                    "pass"
                    if failure is None and not auditor.violations
                    else "fail"
                ),
                "failure": failure,
            }
        )
        if failure is None:
            from src.narrative.narrative_summary import build_ai_interpretation_summary

            narrative_input = build_ai_interpretation_summary(
                world,
                map_name=str(case["map_name"]),
                num_turns=int(case["turns"]),
            )
            _write_exclusive_json(
                output_dir / "interpretive_narrative_input.json", narrative_input
            )
        violations_path = output_dir / "violations.jsonl"
        violations_identity = _write_canonical_jsonl(
            violations_path,
            (item.to_dict() for item in auditor.violations),
        )
        result["audit_artifacts"] = {
            "audit-postings.jsonl": postings_identity,
            "violations.jsonl": violations_identity,
        }
    except Exception as exc:
        result = {
            "schema": CONSERVATION_SCHEMA,
            "suite_spec_sha256": spec.get("suite_spec_sha256"),
            "case_id": case.get("id"),
            "seed": seed,
            "status": "invalid",
            "scheduled_turns": int(case.get("turns", 0)),
            "completed_audited_turns": (
                auditor.completed_audited_world_turns if auditor is not None else 0
            ),
            "violation_count": len(auditor.violations) if auditor is not None else 0,
            "by_invariant": {},
            "violations": [],
            "failure": {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(),
            },
        }
    _write_exclusive_json(output_dir / "worker-result.json", result)
    return 0 if result["status"] == "pass" else 1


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
