"""Plain language:
    Protect the behavior of evaluation source identity.

Technical role:
    Exercise repository state and checks on committed inputs through regression cases.
"""

from copy import deepcopy
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from src.evaluation.artifacts import RunArtifacts, sha256_bytes
from src.evaluation.contract import load_contract
from src.evaluation.narrative_accounting import NarrativeAccountingError
from src.evaluation.narrative_suite import run_narrative_accounting_suite
from src.evaluation.run import EvaluationRun, RunIdentityDriftError


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PRODUCING_COMMIT = "a" * 40


def _workspace() -> Path:
    path = REPOSITORY_ROOT / "reports" / f"evaluation-provenance-test-{uuid4().hex}"
    path.mkdir(parents=True)
    return path


def _source_identity(path: Path, *, committed_sha256: str | None = None) -> dict:
    raw = path.read_bytes()
    working_sha256 = sha256_bytes(raw)
    expected_sha256 = committed_sha256 or working_sha256
    try:
        relative = path.resolve().relative_to(REPOSITORY_ROOT).as_posix()
        inside = True
    except ValueError:
        relative = None
        inside = False
    return {
        "path": str(path.resolve()),
        "repository_relative_path": relative,
        "commit": PRODUCING_COMMIT,
        "inside_repository": inside,
        "tracked_at_commit": inside,
        "byte_identical_to_commit": inside and working_sha256 == expected_sha256,
        "working_sha256": working_sha256,
        "committed_sha256": expected_sha256 if inside else None,
    }


def _run_of_record(
    root: Path,
    *,
    committed_inputs: dict[str, Path] | None = None,
) -> EvaluationRun:
    contract = load_contract()
    contract_source = _source_identity(contract.path)
    inputs = {
        name: _source_identity(path)
        for name, path in (committed_inputs or {}).items()
    }
    repository_identity = {
        "commit": PRODUCING_COMMIT,
        "working_tree": "clean",
        "dirty_fingerprint": None,
        "status_entries": 0,
        "implementation_base_commit": contract.payload["implementation_base_commit"],
        "implementation_base_relation": "ancestor-or-equal",
        "contract_source": contract_source,
        "committed_inputs": inputs,
        "run_of_record_eligibility": {"eligible": True, "reasons": []},
    }
    run = EvaluationRun(
        repository_root=REPOSITORY_ROOT,
        directory=root,
        run_id="provenance-test",
        measurement="performance",
        contract=contract,
        config={"turns": 1},
        config_sha256="b" * 64,
        repository_identity=deepcopy(repository_identity),
        environment={"python_version": "test"},
        artifacts=RunArtifacts(root),
        record_kind="run-of-record",
        _initial_repository_identity=deepcopy(repository_identity),
        _committed_input_paths=dict(committed_inputs or {}),
    )
    run._write_identity_artifacts()
    return run


def _install_identity_observers(monkeypatch, state: dict) -> None:
    monkeypatch.setattr(
        "src.evaluation.run.collect_repository_identity",
        lambda _root: deepcopy(state["repository"]),
    )

    def source_identity(_root, path, *, commit):
        assert commit == PRODUCING_COMMIT
        resolved = Path(path).resolve()
        committed_hash = state["committed_hashes"][resolved]
        return _source_identity(resolved, committed_sha256=committed_hash)

    monkeypatch.setattr(
        "src.evaluation.run.collect_committed_file_identity", source_identity
    )


def _observer_state(run: EvaluationRun) -> dict:
    hashes = {
        run.contract.path.resolve(): run.contract.sha256,
    }
    hashes.update(
        {
            path.resolve(): run._initial_repository_identity["committed_inputs"][
                name
            ]["committed_sha256"]
            for name, path in run._committed_input_paths.items()
        }
    )
    return {
        "repository": {
            "commit": PRODUCING_COMMIT,
            "working_tree": "clean",
            "dirty_fingerprint": None,
            "status_entries": 0,
        },
        "committed_hashes": hashes,
    }


def test_seal_publishes_invalid_if_run_of_record_tree_drifted(monkeypatch):
    root = _workspace()
    try:
        run = _run_of_record(root)
        state = _observer_state(run)
        state["repository"].update(
            {
                "working_tree": "dirty",
                "dirty_fingerprint": "c" * 64,
                "status_entries": 1,
            }
        )
        _install_identity_observers(monkeypatch, state)

        run.seal(status="complete", observations=[{"turns": 1}])

        result = json.loads((root / "result.json").read_text(encoding="utf-8"))
        manifest = json.loads(
            (root / "artifact-manifest.json").read_text(encoding="utf-8")
        )
        assert result["status"] == manifest["status"] == "invalid"
        assert run.sealed_status == "invalid"
        assert any(
            failure.get("requested_status") == "complete"
            for failure in result["failures"]
        )
        assert any(
            failure.get("code") == "working-tree-became-dirty"
            for failure in result["failures"]
        )
        with pytest.raises(RuntimeError, match="already sealed"):
            run.seal(status="complete", observations=[])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_detected_drift_cannot_be_restored_and_tuned_away(monkeypatch):
    root = _workspace()
    try:
        run = _run_of_record(root)
        state = _observer_state(run)
        _install_identity_observers(monkeypatch, state)
        state["repository"]["commit"] = "d" * 40

        with pytest.raises(RunIdentityDriftError):
            run.pre_measurement_execution()

        state["repository"]["commit"] = PRODUCING_COMMIT
        run.seal(status="complete", observations=[])
        result = json.loads((root / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "invalid"
        assert any(
            failure.get("stage") == "pre-measurement-execution"
            and failure.get("code") == "producing-head-changed"
            for failure in result["failures"]
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_pre_external_side_effect_rejects_head_and_input_byte_drift(monkeypatch):
    root = _workspace()
    pricing_path = root / "pricing.json"
    pricing_path.write_text('{"version":1}', encoding="utf-8")
    try:
        run = _run_of_record(
            root / "run",
            committed_inputs={"narrative-pricing-manifest": pricing_path},
        )
        state = _observer_state(run)
        state["repository"]["commit"] = "d" * 40
        pricing_path.write_text('{"version":2}', encoding="utf-8")
        _install_identity_observers(monkeypatch, state)

        with pytest.raises(RunIdentityDriftError) as raised:
            run.pre_external_side_effect()

        assert {failure["code"] for failure in raised.value.failures}.issuperset(
            {
                "producing-head-changed",
                "declared-input-narrative-pricing-manifest-bytes-changed",
            }
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_rechecks_after_pricing_load_and_before_executor():
    root = _workspace()
    pricing_path = root / "pricing.json"
    input_path = root / "input.json"
    pricing_path.write_text(
        json.dumps(
            {
                "schema": "clashvergence.narrative_pricing/1",
                "currency": "USD",
                "status": "frozen",
                "effective_at": "2026-08-17",
                "source_url": "https://example.test/pricing",
                "authorized_spend_usd": "1",
                "models": {
                    "test-model": {
                        "uncached_input_usd_per_million_tokens": "0",
                        "cached_input_usd_per_million_tokens": "0",
                        "output_usd_per_million_tokens": "0",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    input_path.write_text('{"history":"mechanical"}', encoding="utf-8")
    checks = 0
    executor_calls = 0

    def recheck():
        nonlocal checks
        checks += 1
        if checks == 2:
            raise RunIdentityDriftError(
                [
                    {
                        "type": "run-identity-drift",
                        "stage": "pre-external-side-effect",
                        "code": "working-tree-became-dirty",
                    }
                ]
            )

    def executor(_request):
        nonlocal executor_calls
        executor_calls += 1
        raise AssertionError("provider must not be called after provenance drift")

    settings = dict(load_contract().payload["narrative"])
    settings.update({"live_enabled": True, "model": "test-model"})
    try:
        with pytest.raises(RunIdentityDriftError):
            run_narrative_accounting_suite(
                cases=[
                    {
                        "case_id": "static-long-run",
                        "seed": "seed-1",
                        "input_path": str(input_path),
                    }
                ],
                settings=settings,
                pricing_manifest_path=pricing_path,
                output_dir=root / "output",
                executor=executor,
                pre_external_side_effect=recheck,
            )
        assert checks == 2
        assert executor_calls == 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_first_recheck_precedes_pricing_load():
    root = _workspace()

    def recheck():
        raise RunIdentityDriftError(
            [
                {
                    "type": "run-identity-drift",
                    "stage": "pre-external-side-effect",
                    "code": "producing-head-changed",
                }
            ]
        )

    settings = dict(load_contract().payload["narrative"])
    settings.update({"live_enabled": True, "model": "test-model"})
    try:
        with pytest.raises(RunIdentityDriftError):
            run_narrative_accounting_suite(
                cases=[
                    {
                        "case_id": "static-long-run",
                        "seed": "seed-1",
                        "input_path": str(root / "also-missing.json"),
                    }
                ],
                settings=settings,
                pricing_manifest_path=root / "missing-pricing.json",
                output_dir=root / "output",
                executor=lambda _request: None,
                pre_external_side_effect=recheck,
            )
        assert not (root / "output").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_live_narrative_cannot_omit_provenance_callback():
    root = _workspace()
    settings = dict(load_contract().payload["narrative"])
    settings.update({"live_enabled": True, "model": "test-model"})
    try:
        with pytest.raises(NarrativeAccountingError, match="provenance recheck"):
            run_narrative_accounting_suite(
                cases=[
                    {
                        "case_id": "static-long-run",
                        "seed": "seed-1",
                        "input_path": str(root / "missing-input.json"),
                    }
                ],
                settings=settings,
                pricing_manifest_path=root / "missing-pricing.json",
                output_dir=root / "output",
                executor=lambda _request: None,
            )
        assert not (root / "output").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)
