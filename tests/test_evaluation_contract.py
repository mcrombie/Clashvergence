"""Plain language:
    Protect the behavior of the frozen evaluation rules.

Technical role:
    Exercise contract validation, provenance and run setup through regression cases.
"""

import json
from pathlib import Path
import shutil
import uuid

import pytest

from src.evaluation.artifacts import (
    RunArtifacts,
    canonical_json_bytes,
    collect_committed_file_identity,
    collect_repository_identity,
    commit_is_ancestor,
    create_append_only_run_directory,
    sha256_bytes,
)
from src.evaluation.contract import ContractError, load_contract, materialize_contract, validate_contract
from src.evaluation.run import EvaluationRun, RunIdentityError
from src.evaluation.invariants import CAUSE_SIGN_RULES


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def test_committed_contract_is_valid_and_declares_required_exclusions():
    contract = load_contract()

    assert contract.path == REPOSITORY_ROOT / "evaluation" / "contract-v1.json"
    assert len(contract.seed_list) == 5
    assert contract.payload["invariants"]["epsilon"] == 0
    assert contract.payload["performance"]["runtime_acceptance_ceiling"] is None
    assert contract.payload["performance"]["memory"]["baseline"] == {
        "metric": "baseline_rss_bytes",
        "turn": 0,
        "gc_collections_before_sample": 2,
        "sample_phase": "post_stabilization_gc_baseline",
        "sample_timing": (
            "immediately after the second turn-zero garbage collection and before "
            "the first normal turn"
        ),
        "intermediate_sample_phase": "post_first_stabilization_gc_diagnostic",
        "intermediate_sample_role": "included-in-observed-peak-only",
    }
    assert contract.payload["narrative"]["live_enabled"] is False
    assert commit_is_ancestor(
        REPOSITORY_ROOT,
        ancestor=contract.payload["implementation_base_commit"],
        descendant=collect_repository_identity(REPOSITORY_ROOT)["commit"],
    )
    assert {
        "seed-sensitivity analysis",
        "calibration toward authored historical outcomes",
        "judgment of narrative quality",
    }.issubset(set(contract.payload["out_of_scope"]))


def test_contract_does_not_infer_a_missing_denominator():
    payload = load_contract().payload
    del payload["performance"]["turns_per_repetition"]

    with pytest.raises(ContractError, match="turns_per_repetition"):
        validate_contract(payload)


def test_contract_rejects_an_ambiguous_memory_baseline():
    payload = load_contract().payload
    payload["performance"]["memory"]["baseline"]["gc_collections_before_sample"] = 1

    with pytest.raises(ContractError, match="post-stabilization-GC boundary"):
        validate_contract(payload)


def test_frozen_cause_sign_rules_match_the_invariant_evaluator():
    declared = load_contract().payload["invariants"]["cause_sign_rules"]

    for invariant_id, implemented in CAUSE_SIGN_RULES.items():
        assert set(declared[invariant_id]["positive"]) == set(implemented["positive"])
        assert set(declared[invariant_id]["negative"]) == set(implemented["negative"])


def test_contract_rejects_tolerance_and_open_ended_invariant_cause():
    payload = load_contract().payload
    payload["invariants"]["epsilon"] = 0.001
    payload["invariants"]["allowed_causes"].append("other")

    with pytest.raises(ContractError, match="exact integer"):
        validate_contract(payload)


def test_canonical_json_contract_is_byte_stable():
    first = canonical_json_bytes({"z": 1, "a": [2, {"b": "x"}]})
    second = canonical_json_bytes({"a": [2, {"b": "x"}], "z": 1})

    assert first == second == b'{"a":[2,{"b":"x"}],"z":1}\n'


def test_materialized_contract_preserves_frozen_definition():
    contract = load_contract()
    repository = {"commit": "a" * 40, "working_tree": "clean"}
    environment = {"python_version": "test"}

    result = materialize_contract(
        contract,
        repository_identity=repository,
        environment=environment,
    )

    assert result["contract"] == contract.payload
    assert result["contract"] is not contract.payload
    assert result["contract_sha256"] == contract.sha256
    assert result["repository"] == repository


def test_artifact_manifest_has_hashes_and_does_not_self_hash():
    # Avoid pytest's system temp root: some Windows hosts give that root an ACL
    # which the test process can create within but cannot enumerate.
    temp_root = REPOSITORY_ROOT / "reports" / f"evaluation-test-{uuid.uuid4().hex}"
    try:
        artifacts = RunArtifacts(temp_root)
        artifacts.write_json("result.json", {"status": "pass"})
        artifacts.write_text("raw/notes.txt", "one\r\ntwo\r")
        manifest = artifacts.build_manifest(
            run_id="test-run",
            contract_sha256="b" * 64,
            repository_identity={"commit": "a" * 40, "working_tree": "clean"},
            status="pass",
        )
        artifacts.seal_manifest(manifest)

        decoded = json.loads((temp_root / "artifact-manifest.json").read_text(encoding="utf-8"))
        assert [item["path"] for item in decoded["artifacts"]] == ["raw/notes.txt", "result.json"]
        assert (temp_root / "raw" / "notes.txt").read_bytes() == b"one\ntwo\n"
        assert decoded["artifacts"][1]["sha256"] == sha256_bytes(
            (temp_root / "result.json").read_bytes()
        )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def test_append_only_run_directory_is_a_direct_child_and_cannot_be_reused():
    output_root = REPOSITORY_ROOT / "reports" / f"run-directory-test-{uuid.uuid4().hex}"
    try:
        destination = create_append_only_run_directory(output_root, "20260817T120000Z-eval_01")

        assert destination == output_root.resolve() / "20260817T120000Z-eval_01"
        assert destination.is_dir()
        assert destination.parent == output_root.resolve()
        with pytest.raises(FileExistsError):
            create_append_only_run_directory(output_root, "20260817T120000Z-eval_01")
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


@pytest.mark.parametrize(
    "run_id",
    [
        "",
        ".",
        "..",
        "../escape",
        "..\\escape",
        "/absolute",
        "C:\\absolute",
        "nested/child",
        "nested\\child",
        " leading-space",
        "trailing-space ",
        "contains.dot",
        "contains:colon",
        "contains\x00nul",
        "-starts-with-hyphen",
        "CON",
        "com1",
        "a" * 129,
    ],
)
def test_append_only_run_directory_rejects_unsafe_run_ids(run_id):
    output_root = REPOSITORY_ROOT / "reports" / f"run-directory-test-{uuid.uuid4().hex}"
    try:
        with pytest.raises(ValueError, match="run_id"):
            create_append_only_run_directory(output_root, run_id)

        assert not output_root.exists()
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


def test_repository_identity_reports_commit_and_dirty_state():
    identity = collect_repository_identity(REPOSITORY_ROOT)

    assert len(identity["commit"]) == 40
    assert identity["working_tree"] in {"clean", "dirty"}
    if identity["working_tree"] == "dirty":
        assert len(identity["dirty_fingerprint"]) == 64


def test_committed_file_identity_binds_exact_head_blob():
    identity = collect_repository_identity(REPOSITORY_ROOT)
    source = collect_committed_file_identity(
        REPOSITORY_ROOT,
        REPOSITORY_ROOT / "examples" / "atlas-map-reference.png",
        commit=identity["commit"],
    )

    assert source["repository_relative_path"] == "examples/atlas-map-reference.png"
    assert source["inside_repository"] is True
    assert source["tracked_at_commit"] is True
    assert source["byte_identical_to_commit"] is True
    assert source["working_sha256"] == source["committed_sha256"]


def test_run_of_record_rejects_uncommitted_contract_bytes(monkeypatch):
    monkeypatch.setattr(
        "src.evaluation.run.collect_repository_identity",
        lambda _root: {
            "commit": "a" * 40,
            "working_tree": "clean",
            "dirty_fingerprint": None,
            "status_entries": 0,
        },
    )
    monkeypatch.setattr("src.evaluation.run.commit_is_ancestor", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        "src.evaluation.run.collect_committed_file_identity",
        lambda *args, **kwargs: {"byte_identical_to_commit": False},
    )

    with pytest.raises(RunIdentityError, match="tracked at the producing HEAD"):
        EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="performance",
            config={"turns": 1},
        )


def test_billable_operation_cannot_use_diagnostic_committed_input(monkeypatch):
    monkeypatch.setattr(
        "src.evaluation.run.collect_repository_identity",
        lambda _root: {
            "commit": "a" * 40,
            "working_tree": "clean",
            "dirty_fingerprint": None,
            "status_entries": 0,
        },
    )
    monkeypatch.setattr("src.evaluation.run.commit_is_ancestor", lambda *args, **kwargs: True)

    def source_identity(_root, path, **_kwargs):
        return {
            "byte_identical_to_commit": Path(path).name == "contract-v1.json",
        }

    monkeypatch.setattr(
        "src.evaluation.run.collect_committed_file_identity", source_identity
    )
    with pytest.raises(RunIdentityError, match="blocked before any external side effect"):
        EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="narrative-accounting",
            config={"calls": 1},
            allow_dirty_diagnostic=True,
            committed_inputs={
                "narrative-pricing-manifest": REPOSITORY_ROOT / "uncommitted-pricing.json"
            },
            require_run_of_record=True,
        )


def test_evaluation_run_writes_reconstructable_identity_and_seals_once():
    output_root = REPOSITORY_ROOT / "reports" / f"evaluation-run-test-{uuid.uuid4().hex}"
    try:
        run = EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="performance",
            config={"cell": "test", "turns": 3},
            output_root=output_root,
            run_id="one",
            allow_dirty_diagnostic=True,
        )
        run.pre_measurement_execution()
        run.seal(
            status="complete",
            observations=[{"elapsed_seconds": 1.0}],
            denominators={"measured_turns": 3},
            ceilings={"runtime_seconds": None},
        )

        result = json.loads((run.directory / "result.json").read_text(encoding="utf-8"))
        materialized = json.loads(
            (run.directory / "materialized-contract.json").read_text(encoding="utf-8")
        )
        assert result["config_sha256"] == materialized["run"]["config_sha256"]
        assert result["status"] == run.sealed_status == "complete"
        assert materialized["repository"]["commit"] == collect_repository_identity(REPOSITORY_ROOT)["commit"]
        assert materialized["repository"]["implementation_base_relation"] == "ancestor-or-equal"
        with pytest.raises(RuntimeError, match="already sealed"):
            run.seal(status="complete", observations=[])
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


def test_evaluation_run_reopens_without_mutating_existing_artifacts():
    output_root = REPOSITORY_ROOT / "reports" / f"evaluation-reopen-test-{uuid.uuid4().hex}"
    try:
        run = EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume", "workers": 2},
            output_root=output_root,
            run_id="resume-one",
            allow_dirty_diagnostic=True,
        )
        partial = run.directory / "raw" / "case-01-seed-001" / "audit.jsonl.partial"
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b"retained interruption evidence\n")
        before = {
            path.relative_to(run.directory): path.read_bytes()
            for path in run.directory.rglob("*")
            if path.is_file()
        }

        reopened = EvaluationRun.reopen(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume", "workers": 2},
            output_root=output_root,
            run_id="resume-one",
        )

        assert reopened.config_sha256 == run.config_sha256
        assert reopened.record_kind == run.record_kind
        assert {
            path.relative_to(run.directory): path.read_bytes()
            for path in run.directory.rglob("*")
            if path.is_file()
        } == before
        reopened.seal(
            status="invalid",
            observations=[],
            failures=[{"type": "interrupted-worker"}],
            denominators={"completed_audited_turns": 0},
            ceilings={"residual_tolerance": 0},
        )
        manifest = json.loads(
            (run.directory / "artifact-manifest.json").read_text(encoding="utf-8")
        )
        manifested = {row["path"] for row in manifest["artifacts"]}
        actual = {
            path.relative_to(run.directory).as_posix()
            for path in run.directory.rglob("*")
            if path.is_file() and path.name != "artifact-manifest.json"
        }
        assert manifested == actual
        assert partial.relative_to(run.directory).as_posix() in manifested
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


@pytest.mark.parametrize(
    ("terminal_name", "message"),
    [
        ("result.json", "unable to read existing run identity artifact"),
        ("artifact-manifest.json", "sealed evaluation run"),
    ],
)
def test_evaluation_run_refuses_malformed_or_manifested_terminal_artifact(
    terminal_name, message
):
    output_root = REPOSITORY_ROOT / "reports" / f"evaluation-reopen-test-{uuid.uuid4().hex}"
    try:
        run = EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume"},
            output_root=output_root,
            run_id="terminal-artifact",
            allow_dirty_diagnostic=True,
        )
        terminal = run.directory / terminal_name
        terminal.write_bytes(b"")
        before = {path: path.read_bytes() for path in run.directory.rglob("*") if path.is_file()}

        with pytest.raises(RunIdentityError, match=message):
            EvaluationRun.reopen(
                repository_root=REPOSITORY_ROOT,
                measurement="conservation",
                config={"suite": "resume"},
                output_root=output_root,
                run_id="terminal-artifact",
            )

        assert {path: path.read_bytes() for path in before} == before
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


def test_evaluation_run_recovers_result_without_rewriting_it():
    output_root = REPOSITORY_ROOT / "reports" / f"evaluation-reopen-test-{uuid.uuid4().hex}"
    try:
        run = EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume"},
            output_root=output_root,
            run_id="result-only",
            allow_dirty_diagnostic=True,
        )
        result = run.result_envelope(
            status="pass",
            observations=[{"status": "pass"}],
            denominators={"completed_audited_turns": 1},
            ceilings={"residual_tolerance": 0},
        )
        result_path = run.directory / "result.json"
        result_path.write_bytes(canonical_json_bytes(result))
        result_bytes = result_path.read_bytes()

        reopened = EvaluationRun.reopen(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume"},
            output_root=output_root,
            run_id="result-only",
        )
        assert reopened.has_unmanifested_result is True
        reopened.finalize_unmanifested_result()

        assert result_path.read_bytes() == result_bytes
        manifest = json.loads(
            (run.directory / "artifact-manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["status"] == "pass"
        assert "result.json" in {row["path"] for row in manifest["artifacts"]}
    finally:
        shutil.rmtree(output_root, ignore_errors=True)


def test_persisted_provenance_failure_survives_reopen(monkeypatch):
    output_root = REPOSITORY_ROOT / "reports" / f"evaluation-reopen-test-{uuid.uuid4().hex}"
    failure = {
        "type": "run-identity-drift",
        "stage": "pre-measurement-execution",
        "code": "injected-drift",
        "message": "test drift",
        "expected": "original",
        "observed": "changed",
    }
    try:
        run = EvaluationRun.create(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume"},
            output_root=output_root,
            run_id="drift-event",
            allow_dirty_diagnostic=True,
        )
        monkeypatch.setattr(
            run,
            "_provenance_drift_failures",
            lambda *, stage: [{**failure, "stage": stage}],
        )
        with pytest.raises(RunIdentityError):
            run.pre_measurement_execution()
        event_path = run.directory / "provenance-event-001.json"
        assert event_path.is_file()
        event_path.rename(run.directory / ".provenance-event-001.json.crash.partial")

        reopened = EvaluationRun.reopen(
            repository_root=REPOSITORY_ROOT,
            measurement="conservation",
            config={"suite": "resume"},
            output_root=output_root,
            run_id="drift-event",
        )
        reopened.seal(status="pass", observations=[])
        result = json.loads((run.directory / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "invalid"
        assert any(item.get("code") == "injected-drift" for item in result["failures"])
    finally:
        shutil.rmtree(output_root, ignore_errors=True)
