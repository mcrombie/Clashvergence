"""Append-only lifecycle for reconstructable evaluation runs."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping
import traceback

from src.evaluation.artifacts import (
    RunArtifacts,
    canonical_json_sha256,
    commit_is_ancestor,
    collect_committed_file_identity,
    collect_environment,
    collect_repository_identity,
    create_append_only_run_directory,
    utc_run_id,
)
from src.evaluation.contract import LoadedContract, load_contract, materialize_contract


RESULT_SCHEMA = "clashvergence.evaluation_result/1"
MEASUREMENTS = frozenset(
    {"determinism", "conservation", "performance", "narrative-accounting"}
)
TERMINAL_STATUSES = frozenset(
    {"pass", "fail", "complete", "invalid", "blocked", "uncomputable"}
)


class RunIdentityError(RuntimeError):
    """Raised when a requested run of record cannot satisfy identity rules."""


class RunIdentityDriftError(RunIdentityError):
    """Raised before an external side effect when frozen run identity drifted."""

    def __init__(self, failures: Iterable[Mapping[str, Any]]):
        self.failures = tuple(dict(failure) for failure in failures)
        codes = ", ".join(str(failure.get("code")) for failure in self.failures)
        super().__init__(f"evaluation run provenance changed after creation: {codes}")


@dataclass
class EvaluationRun:
    repository_root: Path
    directory: Path
    run_id: str
    measurement: str
    contract: LoadedContract
    config: dict[str, Any]
    config_sha256: str
    repository_identity: dict[str, Any]
    environment: dict[str, Any]
    artifacts: RunArtifacts
    record_kind: str
    _initial_repository_identity: dict[str, Any] = field(
        default_factory=dict, repr=False
    )
    _committed_input_paths: dict[str, Path] = field(default_factory=dict, repr=False)
    _sealed: bool = False
    _sealed_status: str | None = None
    _detected_provenance_failures: list[dict[str, Any]] = field(
        default_factory=list, repr=False
    )

    @classmethod
    def create(
        cls,
        *,
        repository_root: Path | str,
        measurement: str,
        config: Mapping[str, Any],
        contract_path: Path | str | None = None,
        output_root: Path | str | None = None,
        run_id: str | None = None,
        allow_dirty_diagnostic: bool = False,
        committed_inputs: Mapping[str, Path | str] | None = None,
        require_run_of_record: bool = False,
    ) -> "EvaluationRun":
        root = Path(repository_root).resolve()
        if measurement not in MEASUREMENTS:
            raise ValueError(f"unsupported measurement: {measurement!r}")
        contract = load_contract(contract_path) if contract_path is not None else load_contract()
        repository_identity = collect_repository_identity(root)
        implementation_base = str(contract.payload["implementation_base_commit"])
        base_is_ancestor = commit_is_ancestor(
            root,
            ancestor=implementation_base,
            descendant=str(repository_identity["commit"]),
        )
        repository_identity["implementation_base_commit"] = implementation_base
        repository_identity["implementation_base_relation"] = (
            "ancestor-or-equal" if base_is_ancestor else "unrelated"
        )
        if not base_is_ancestor:
            raise RunIdentityError(
                "The producing HEAD is not the frozen implementation base commit or one of "
                "its descendants; this contract does not apply to the checked-out lineage."
            )
        contract_source = collect_committed_file_identity(
            root,
            contract.path,
            commit=str(repository_identity["commit"]),
        )
        repository_identity["contract_source"] = contract_source
        clean = repository_identity["working_tree"] == "clean"
        contract_is_committed = bool(contract_source["byte_identical_to_commit"])
        committed_input_sources: dict[str, dict[str, Any]] = {}
        for name, path in sorted((committed_inputs or {}).items()):
            if not name:
                raise ValueError("committed input names must be nonempty")
            committed_input_sources[str(name)] = collect_committed_file_identity(
                root,
                path,
                commit=str(repository_identity["commit"]),
            )
        repository_identity["committed_inputs"] = committed_input_sources
        uncommitted_inputs = [
            name
            for name, source in committed_input_sources.items()
            if not source["byte_identical_to_commit"]
        ]
        record_eligible = clean and contract_is_committed and not uncommitted_inputs
        ineligibility_reasons = []
        if not clean:
            ineligibility_reasons.append("working-tree-not-clean")
        if not contract_is_committed:
            ineligibility_reasons.append("contract-not-byte-identical-to-producing-commit")
        ineligibility_reasons.extend(
            f"{name}-not-byte-identical-to-producing-commit"
            for name in uncommitted_inputs
        )
        repository_identity["run_of_record_eligibility"] = {
            "eligible": record_eligible,
            "reasons": ineligibility_reasons,
        }
        if not record_eligible and not allow_dirty_diagnostic:
            raise RunIdentityError(
                "A run of record requires a clean working tree and a selected contract "
                "plus every declared committed input whose bytes are tracked at the "
                "producing HEAD. Commit the harness, simulation, contract, and declared "
                "inputs, or pass allow_dirty_diagnostic=True for a result which is "
                "explicitly not a run of record."
            )
        if require_run_of_record and not record_eligible:
            raise RunIdentityError(
                "This operation requires a run of record; diagnostic execution is "
                "blocked before any external side effect."
            )

        record_kind = "run-of-record" if record_eligible else "dirty-diagnostic"
        resolved_run_id = run_id or utc_run_id(measurement)
        if output_root is None:
            root_setting = root / contract.payload["publication"]["output_root"]
        else:
            root_setting = Path(output_root)
            if not root_setting.is_absolute():
                root_setting = root / root_setting
        directory = create_append_only_run_directory(root_setting, resolved_run_id)
        artifacts = RunArtifacts(directory)
        environment = collect_environment()
        config_payload = dict(config)
        config_sha256 = canonical_json_sha256(config_payload)
        run = cls(
            repository_root=root,
            directory=directory,
            run_id=resolved_run_id,
            measurement=measurement,
            contract=contract,
            config=config_payload,
            config_sha256=config_sha256,
            repository_identity=repository_identity,
            environment=environment,
            artifacts=artifacts,
            record_kind=record_kind,
            _initial_repository_identity=deepcopy(repository_identity),
            _committed_input_paths={
                str(name): Path(path).resolve()
                for name, path in sorted((committed_inputs or {}).items())
            },
        )
        run._write_identity_artifacts()
        return run

    def _write_identity_artifacts(self) -> None:
        materialized = materialize_contract(
            self.contract,
            repository_identity=self.repository_identity,
            environment=self.environment,
        )
        materialized["run"] = {
            "run_id": self.run_id,
            "measurement": self.measurement,
            "record_kind": self.record_kind,
            "config_sha256": self.config_sha256,
        }
        self.artifacts.write_json("materialized-contract.json", materialized)
        self.artifacts.write_json("config.json", self.config)
        self.artifacts.write_json("environment.json", self.environment)

    def result_envelope(
        self,
        *,
        status: str,
        observations: Iterable[Mapping[str, Any]],
        failures: Iterable[Mapping[str, Any]] = (),
        denominators: Mapping[str, Any] | None = None,
        ceilings: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"unsupported terminal status: {status!r}")
        return {
            "schema": RESULT_SCHEMA,
            "measurement": self.measurement,
            "status": status,
            "record_kind": self.record_kind,
            "contract_sha256": self.contract.sha256,
            "config_sha256": self.config_sha256,
            "observations": [dict(item) for item in observations],
            "failures": [dict(item) for item in failures],
            "denominators": dict(denominators or {}),
            "ceilings": dict(ceilings or {}),
        }

    @staticmethod
    def _drift_failure(
        *,
        stage: str,
        code: str,
        message: str,
        expected: Any = None,
        observed: Any = None,
    ) -> dict[str, Any]:
        return {
            "type": "run-identity-drift",
            "stage": stage,
            "code": code,
            "message": message,
            "expected": expected,
            "observed": observed,
        }

    def _source_drift_failures(
        self,
        *,
        stage: str,
        label: str,
        path: Path,
        expected: Mapping[str, Any],
        producing_commit: str,
    ) -> list[dict[str, Any]]:
        failures: list[dict[str, Any]] = []
        try:
            observed = collect_committed_file_identity(
                self.repository_root,
                path,
                commit=producing_commit,
            )
        except Exception as exc:
            return [
                self._drift_failure(
                    stage=stage,
                    code=f"{label}-unreadable",
                    message=(
                        f"Unable to revalidate {label} against the producing commit: "
                        f"{type(exc).__name__}: {exc}"
                    ),
                    expected=dict(expected),
                    observed=None,
                )
            ]

        expected_working_hash = expected.get("working_sha256")
        if expected_working_hash is None and label == "contract-source":
            expected_working_hash = self.contract.sha256
        if observed.get("working_sha256") != expected_working_hash:
            failures.append(
                self._drift_failure(
                    stage=stage,
                    code=f"{label}-bytes-changed",
                    message=f"The exact {label} bytes changed after run creation.",
                    expected=expected_working_hash,
                    observed=observed.get("working_sha256"),
                )
            )

        if self.record_kind == "run-of-record":
            committed_fields = (
                "inside_repository",
                "tracked_at_commit",
                "byte_identical_to_commit",
                "repository_relative_path",
                "committed_sha256",
            )
            expected_committed = {
                name: expected.get(name) for name in committed_fields
            }
            observed_committed = {
                name: observed.get(name) for name in committed_fields
            }
            if (
                observed.get("inside_repository") is not True
                or observed.get("tracked_at_commit") is not True
                or observed.get("byte_identical_to_commit") is not True
                or observed_committed != expected_committed
            ):
                failures.append(
                    self._drift_failure(
                        stage=stage,
                        code=f"{label}-commit-binding-changed",
                        message=(
                            f"The {label} is no longer the exact file tracked at the "
                            "producing commit."
                        ),
                        expected=expected_committed,
                        observed=observed_committed,
                    )
                )
        return failures

    def _provenance_drift_failures(self, *, stage: str) -> list[dict[str, Any]]:
        """Re-observe every identity input without changing the frozen snapshot."""

        initial = self._initial_repository_identity or self.repository_identity
        producing_commit = str(initial["commit"])
        try:
            observed_repository = collect_repository_identity(self.repository_root)
        except Exception as exc:
            return [
                self._drift_failure(
                    stage=stage,
                    code="repository-identity-unavailable",
                    message=(
                        "Unable to re-observe repository identity: "
                        f"{type(exc).__name__}: {exc}"
                    ),
                    expected={
                        "commit": producing_commit,
                        "working_tree": initial.get("working_tree"),
                    },
                    observed=None,
                )
            ]

        failures: list[dict[str, Any]] = []
        if observed_repository.get("commit") != producing_commit:
            failures.append(
                self._drift_failure(
                    stage=stage,
                    code="producing-head-changed",
                    message="Git HEAD changed after run creation.",
                    expected=producing_commit,
                    observed=observed_repository.get("commit"),
                )
            )

        if self.record_kind == "run-of-record":
            if observed_repository.get("working_tree") != "clean":
                failures.append(
                    self._drift_failure(
                        stage=stage,
                        code="working-tree-became-dirty",
                        message="A run-of-record working tree became dirty after creation.",
                        expected="clean",
                        observed={
                            "working_tree": observed_repository.get("working_tree"),
                            "dirty_fingerprint": observed_repository.get("dirty_fingerprint"),
                            "status_entries": observed_repository.get("status_entries"),
                        },
                    )
                )
        else:
            expected_dirty_identity = {
                "working_tree": initial.get("working_tree"),
                "dirty_fingerprint": initial.get("dirty_fingerprint"),
                "status_entries": initial.get("status_entries"),
            }
            observed_dirty_identity = {
                "working_tree": observed_repository.get("working_tree"),
                "dirty_fingerprint": observed_repository.get("dirty_fingerprint"),
                "status_entries": observed_repository.get("status_entries"),
            }
            if observed_dirty_identity != expected_dirty_identity:
                failures.append(
                    self._drift_failure(
                        stage=stage,
                        code="diagnostic-working-tree-changed",
                        message="The dirty diagnostic working-tree identity changed after creation.",
                        expected=expected_dirty_identity,
                        observed=observed_dirty_identity,
                    )
                )

        contract_source = initial.get("contract_source")
        if not isinstance(contract_source, Mapping):
            failures.append(
                self._drift_failure(
                    stage=stage,
                    code="contract-source-snapshot-missing",
                    message="The initial contract-source identity is unavailable.",
                    expected="recorded contract source",
                    observed=contract_source,
                )
            )
        else:
            failures.extend(
                self._source_drift_failures(
                    stage=stage,
                    label="contract-source",
                    path=self.contract.path,
                    expected=contract_source,
                    producing_commit=producing_commit,
                )
            )

        initial_inputs = initial.get("committed_inputs", {})
        if not isinstance(initial_inputs, Mapping):
            failures.append(
                self._drift_failure(
                    stage=stage,
                    code="declared-input-snapshot-missing",
                    message="The initial declared committed-input identities are unavailable.",
                    expected="mapping",
                    observed=initial_inputs,
                )
            )
            initial_inputs = {}
        if set(initial_inputs) != set(self._committed_input_paths):
            failures.append(
                self._drift_failure(
                    stage=stage,
                    code="declared-input-set-changed",
                    message="The declared committed-input set changed after run creation.",
                    expected=sorted(initial_inputs),
                    observed=sorted(self._committed_input_paths),
                )
            )
        for name in sorted(set(initial_inputs) & set(self._committed_input_paths)):
            source = initial_inputs[name]
            if not isinstance(source, Mapping):
                failures.append(
                    self._drift_failure(
                        stage=stage,
                        code=f"declared-input-{name}-snapshot-missing",
                        message=f"The initial identity for declared input {name!r} is invalid.",
                        expected="mapping",
                        observed=source,
                    )
                )
                continue
            failures.extend(
                self._source_drift_failures(
                    stage=stage,
                    label=f"declared-input-{name}",
                    path=self._committed_input_paths[name],
                    expected=source,
                    producing_commit=producing_commit,
                )
            )
        return failures

    def pre_external_side_effect(self) -> None:
        """Fail closed if a billable operation no longer has frozen provenance."""

        if self._sealed:
            raise RuntimeError("evaluation run is already sealed")
        if self.record_kind != "run-of-record":
            raise RunIdentityError(
                "External side effects require a run of record; diagnostic execution "
                "is blocked before provider or pricing access."
            )
        failures = self._provenance_drift_failures(stage="pre-external-side-effect")
        if failures:
            self._detected_provenance_failures.extend(deepcopy(failures))
            raise RunIdentityDriftError(failures)

    def pre_measurement_execution(self) -> None:
        """Reject identity drift immediately before launching measurement work."""

        if self._sealed:
            raise RuntimeError("evaluation run is already sealed")
        failures = self._provenance_drift_failures(stage="pre-measurement-execution")
        if failures:
            self._detected_provenance_failures.extend(deepcopy(failures))
            raise RunIdentityDriftError(failures)

    @property
    def sealed_status(self) -> str | None:
        """Return the effective published status, including drift invalidation."""

        return self._sealed_status

    def seal(
        self,
        *,
        status: str,
        observations: Iterable[Mapping[str, Any]],
        failures: Iterable[Mapping[str, Any]] = (),
        denominators: Mapping[str, Any] | None = None,
        ceilings: Mapping[str, Any] | None = None,
    ) -> Path:
        """Write the result and final manifest once; never replace either."""

        if self._sealed:
            raise RuntimeError("evaluation run is already sealed")
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"unsupported terminal status: {status!r}")
        failure_list = [dict(item) for item in failures]
        provenance_failures = deepcopy(self._detected_provenance_failures)
        for failure in self._provenance_drift_failures(stage="final-seal"):
            if failure not in provenance_failures:
                provenance_failures.append(failure)
        effective_status = "invalid" if provenance_failures else status
        if provenance_failures:
            failure_list.append(
                {
                    "type": "requested-terminal-status-invalidated",
                    "stage": "final-seal",
                    "requested_status": status,
                    "message": (
                        "The requested terminal status was not published because run "
                        "provenance changed after creation."
                    ),
                }
            )
            failure_list.extend(provenance_failures)
        result = self.result_envelope(
            status=effective_status,
            observations=observations,
            failures=failure_list,
            denominators=denominators,
            ceilings=ceilings,
        )
        self.artifacts.write_json("result.json", result)
        manifest = self.artifacts.build_manifest(
            run_id=self.run_id,
            contract_sha256=self.contract.sha256,
            repository_identity=self.repository_identity,
            status=effective_status,
            failures=failure_list,
        )
        path = self.artifacts.seal_manifest(manifest)
        self._sealed = True
        self._sealed_status = effective_status
        return path

    def publish_exception(
        self,
        exc: BaseException,
        *,
        denominators: Mapping[str, Any] | None = None,
        ceilings: Mapping[str, Any] | None = None,
    ) -> Path:
        """Retain an unexpected crash as a failed outcome with its traceback."""

        failure = {
            "type": type(exc).__name__,
            "message": str(exc),
            "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
        }
        return self.seal(
            status="fail",
            observations=[],
            failures=[failure],
            denominators=denominators,
            ceilings=ceilings,
        )
