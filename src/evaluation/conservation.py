"""Process-isolated runner for exact conservation-invariant audits."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
import argparse
import json
import os
import subprocess
import sys
import traceback

from src.evaluation.artifacts import (
    canonical_json_bytes,
    canonical_json_sha256,
    write_canonical_json,
)


CONSERVATION_SCHEMA = "clashvergence.conservation_suite/1"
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


def _require_suite_spec_sha256(spec: Mapping[str, Any]) -> str:
    digest = spec.get("suite_spec_sha256")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        raise ValueError("worker spec requires a lowercase hexadecimal suite_spec_sha256")
    return digest


def _write_canonical_jsonl(path: Path | str, rows: Iterable[Mapping[str, Any]]) -> None:
    """Publish canonical JSONL atomically without duplicating it in memory."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"canonical JSONL destination already exists: {destination}")

    staging = destination.with_name(f"{destination.name}.partial")
    handle = staging.open("xb")
    try:
        with handle:
            for row in rows:
                handle.write(canonical_json_bytes(row))
        if destination.exists():
            raise FileExistsError(
                f"canonical JSONL destination already exists: {destination}"
            )
        staging.replace(destination)
    except BaseException:
        staging.unlink(missing_ok=True)
        raise


def run_conservation_suite(
    *,
    cases: Iterable[Mapping[str, Any]],
    seed_list: Sequence[str],
    output_dir: Path | str,
    repository_root: Path | str,
    python_executable: Path | str | None = None,
    python_hash_seed: str = "0",
) -> dict[str, Any]:
    """Audit every frozen `(case, seed)` once and retain all outcomes."""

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

    destination = Path(output_dir).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"conservation output directory is not empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    root = Path(repository_root).resolve()
    executable = str(Path(python_executable or sys.executable).resolve())
    suite_spec = {
        "schema": CONSERVATION_SCHEMA,
        "cases": normalized_cases,
        "seed_list": normalized_seeds,
        "python_hash_seed": str(python_hash_seed),
    }
    suite_spec["suite_spec_sha256"] = canonical_json_sha256(suite_spec)
    write_canonical_json(destination / "suite-spec.json", suite_spec)

    observations: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    occurrence_counts: Counter[str] = Counter()
    completed_turns = 0
    scheduled_turns = sum(int(case["turns"]) for case in normalized_cases) * len(normalized_seeds)

    for case_index, case in enumerate(normalized_cases, start=1):
        for seed_index, seed in enumerate(normalized_seeds, start=1):
            label = f"case-{case_index:02d}-seed-{seed_index:03d}"
            case_dir = destination / label
            case_dir.mkdir()
            spec = {
                "schema": CONSERVATION_SCHEMA,
                "suite_spec_sha256": suite_spec["suite_spec_sha256"],
                "repository_root": str(root),
                "case": case,
                "seed": seed,
            }
            spec_path = case_dir / "worker-spec.json"
            write_canonical_json(spec_path, spec)
            env = os.environ.copy()
            env["PYTHONHASHSEED"] = str(python_hash_seed)
            # AI naming must remain off even when .env.local contains a key.
            env["CLASHVERGENCE_ENABLE_AI_FACTION_NAMING"] = "0"
            completed = subprocess.run(
                [
                    executable,
                    "-m",
                    "src.evaluation.conservation",
                    "worker",
                    "--spec",
                    str(spec_path),
                    "--output-dir",
                    str(case_dir),
                ],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            (case_dir / "worker.stdout.txt").write_text(
                completed.stdout.replace("\r\n", "\n").replace("\r", "\n"),
                encoding="utf-8",
            )
            (case_dir / "worker.stderr.txt").write_text(
                completed.stderr.replace("\r\n", "\n").replace("\r", "\n"),
                encoding="utf-8",
            )
            result_path = case_dir / "worker-result.json"
            if not result_path.is_file():
                failure = {
                    "case_id": case["id"],
                    "seed": seed,
                    "type": "missing-audit-data",
                    "returncode": completed.returncode,
                    "result_artifact_present": False,
                }
                failures.append(failure)
                observations.append(
                    {**failure, "status": "invalid", "completed_audited_turns": 0}
                )
                continue
            result = json.loads(result_path.read_text(encoding="utf-8"))
            audit_artifacts_present = all(
                (case_dir / name).is_file()
                for name in ("audit-postings.jsonl", "violations.jsonl")
            )
            by_invariant = result.get("by_invariant")
            result_invariant_ids = (
                set(by_invariant) if isinstance(by_invariant, dict) else set()
            )
            result_status = result.get("status")
            completed_for_case = int(result.get("completed_audited_turns", 0))
            result_is_complete_audit_record = (
                result_status in {"pass", "fail", "invalid"}
                and audit_artifacts_present
                and isinstance(result.get("violations"), list)
                and REQUIRED_INVARIANT_IDS.issubset(result_invariant_ids)
                and result.get("suite_spec_sha256") == suite_spec["suite_spec_sha256"]
                and 0 <= completed_for_case <= int(case["turns"])
                and not (
                    result_status == "pass"
                    and completed_for_case != int(case["turns"])
                )
            )
            if not result_is_complete_audit_record:
                result["status"] = "invalid"
                result["invalid_reason"] = "missing-or-inconsistent-audit-data"
            observations.append(result)
            completed_turns += completed_for_case
            invariant_rows = by_invariant if isinstance(by_invariant, dict) else {}
            for invariant_id, item in invariant_rows.items():
                occurrence_counts[str(invariant_id)] += int(item.get("violation_count", 0))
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
    write_canonical_json(destination / "summary.json", summary)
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
        from src.simulation import run_turn

        world = create_world_for_case(
            case,
            seed=seed,
            repository_root=spec["repository_root"],
        )
        auditor = ConservationAuditor(seed=seed, config=str(case["id"]))
        failure = None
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
            from src.ai_interpretation import build_ai_interpretation_summary

            narrative_input = build_ai_interpretation_summary(
                world,
                map_name=str(case["map_name"]),
                num_turns=int(case["turns"]),
            )
            write_canonical_json(
                output_dir / "interpretive_narrative_input.json",
                narrative_input,
            )
        postings_path = output_dir / "audit-postings.jsonl"
        _write_canonical_jsonl(
            postings_path,
            (posting.to_dict() for posting in auditor.postings),
        )
        violations_path = output_dir / "violations.jsonl"
        _write_canonical_jsonl(
            violations_path,
            (item.to_dict() for item in auditor.violations),
        )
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
    write_canonical_json(output_dir / "worker-result.json", result)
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
