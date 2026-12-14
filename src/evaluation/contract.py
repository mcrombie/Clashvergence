"""Plain language:
    Define what counts as a valid evaluation configuration.

Technical role:
    Load, validate and materialize the versioned JSON contract without modifying the
    frozen source.

Frozen evaluation-contract loading and validation.

The committed contract defines measurement semantics.  A run materializes that
contract with the producing repository identity; measurement outcomes never
rewrite either document.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import json


CONTRACT_SCHEMA = "clashvergence.evaluation_contract/1"
DEFAULT_CONTRACT_PATH = Path(__file__).resolve().parents[2] / "evaluation" / "contract-v1.json"


class ContractError(ValueError):
    """Raised when an evaluation contract is incomplete or inconsistent."""


@dataclass(frozen=True)
class LoadedContract:
    path: Path
    payload: dict[str, Any]
    sha256: str

    @property
    def contract_id(self) -> str:
        return str(self.payload["contract_id"])

    @property
    def seed_list(self) -> tuple[str, ...]:
        return tuple(str(seed) for seed in self.payload["seed_list"])


def _require_mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ContractError(f"{label} must be a JSON object")
    return value


def _require_positive_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ContractError(f"{label} must be a positive integer")
    return value


def _require_key(mapping: Mapping[str, Any], key: str, label: str) -> Any:
    if key not in mapping:
        raise ContractError(f"{label}.{key} must be declared explicitly")
    return mapping[key]


def _validate_case_configs(configs: object, label: str) -> list[Mapping[str, Any]]:
    if not isinstance(configs, list) or not configs:
        raise ContractError(f"{label} must be a non-empty JSON array")
    seen_ids: set[str] = set()
    validated: list[Mapping[str, Any]] = []
    for index, config in enumerate(configs):
        mapping = _require_mapping(config, f"{label}[{index}]")
        case_id = str(mapping.get("id") or "")
        if not case_id or case_id in seen_ids:
            raise ContractError(f"{label}[{index}].id must be non-empty and unique")
        seen_ids.add(case_id)
        _require_positive_int(mapping.get("turns"), f"{label}[{index}].turns")
        if not str(mapping.get("map_name") or ""):
            raise ContractError(f"{label}[{index}].map_name is required")
        _require_positive_int(mapping.get("num_factions"), f"{label}[{index}].num_factions")
        if not isinstance(mapping.get("randomize_order"), bool):
            raise ContractError(f"{label}[{index}].randomize_order must be declared as a boolean")
        _require_key(mapping, "map_file", f"{label}[{index}]")
        _require_key(mapping, "map_generation_config", f"{label}[{index}]")
        validated.append(mapping)
    return validated


def validate_contract(payload: Mapping[str, Any]) -> None:
    """Validate the closed mechanical portion of contract v1.

    This intentionally does not infer defaults.  An omitted denominator,
    artifact list, retry policy, or exclusion is a contract defect.
    """

    if payload.get("schema") != CONTRACT_SCHEMA:
        raise ContractError(f"unsupported contract schema: {payload.get('schema')!r}")
    if payload.get("status") != "frozen":
        raise ContractError("evaluation contract status must be frozen")
    if not str(payload.get("contract_id") or "").strip():
        raise ContractError("contract_id is required")
    base_commit = str(payload.get("implementation_base_commit") or "")
    if len(base_commit) != 40 or any(character not in "0123456789abcdef" for character in base_commit):
        raise ContractError("implementation_base_commit must be a full lowercase Git hash")

    seed_list = payload.get("seed_list")
    if not isinstance(seed_list, list) or not seed_list:
        raise ContractError("seed_list must be a non-empty JSON array")
    normalized_seeds = [str(seed) for seed in seed_list]
    if any(not seed for seed in normalized_seeds) or len(set(normalized_seeds)) != len(normalized_seeds):
        raise ContractError("seed_list entries must be non-empty and unique")

    identity = _require_mapping(payload.get("run_identity"), "run_identity")
    if identity.get("runs_of_record_require_clean_tree") is not True:
        raise ContractError("runs of record must require a clean working tree")
    if identity.get("commit_algorithm") != "git-rev-parse-HEAD":
        raise ContractError("run_identity.commit_algorithm must be git-rev-parse-HEAD")
    if identity.get("implementation_base_relation") != "ancestor-or-equal-of-producing-head":
        raise ContractError(
            "run_identity.implementation_base_relation must bind the base commit "
            "as an ancestor-or-equal of the producing HEAD"
        )
    if identity.get("producing_commit_binding") != "materialized-contract.repository.commit":
        raise ContractError(
            "run_identity.producing_commit_binding must name the materialized repository commit"
        )
    committed_rule = "inside-repository-tracked-at-producing-head-and-byte-identical"
    if identity.get("contract_source_rule") != committed_rule:
        raise ContractError("run_identity.contract_source_rule must bind exact committed bytes")
    if identity.get("declared_committed_input_rule") != committed_rule:
        raise ContractError(
            "run_identity.declared_committed_input_rule must bind exact committed bytes"
        )
    if identity.get("live_external_side_effect_rule") != "run-of-record-only":
        raise ContractError("live external side effects must require a run of record")
    if identity.get("revalidation_observations") != [
        "producing-head-unchanged",
        "run-of-record-working-tree-clean",
        "contract-bytes-identical-to-producing-head",
        "each-declared-input-bytes-identical-to-producing-head",
    ]:
        raise ContractError("run_identity.revalidation_observations must be frozen exactly")
    if identity.get("dirty_diagnostic_stability_rule") != (
        "same-producing-head-and-unchanged-working-tree-fingerprint-and-source-bytes"
    ):
        raise ContractError("dirty diagnostic identity stability must be frozen exactly")
    if identity.get("pre_measurement_execution_revalidation_point") != (
        "immediately-before-suite-or-worker-launch"
    ):
        raise ContractError("pre-measurement revalidation point must be frozen exactly")
    if identity.get("pre_external_side_effect_revalidation_points") != [
        "before-pricing-manifest-load",
        "immediately-before-each-provider-attempt",
    ]:
        raise ContractError("external-side-effect revalidation points must be frozen exactly")
    if identity.get("final_seal_revalidation_point") != (
        "immediately-before-result-and-manifest-write"
    ):
        raise ContractError("final seal revalidation point must be frozen exactly")
    if identity.get("provenance_drift_terminal_status") != "invalid":
        raise ContractError("provenance drift must publish terminal status invalid")

    determinism = _require_mapping(payload.get("determinism"), "determinism")
    artifacts = determinism.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts or len(artifacts) != len(set(artifacts)):
        raise ContractError("determinism.artifacts must be non-empty")
    salts = determinism.get("python_hash_seeds")
    if not isinstance(salts, list) or len(salts) < 2:
        raise ContractError("determinism requires at least two Python hash seeds")
    replicas = _require_positive_int(determinism.get("replicas_per_case"), "determinism.replicas_per_case")
    if replicas != len(salts):
        raise ContractError("determinism replicas_per_case must equal the hash-seed count")
    determinism_cases = _validate_case_configs(
        determinism.get("configs"), "determinism.configs"
    )
    if determinism.get("compare_split_resume") is not True:
        raise ContractError("determinism must include a true split-process resume comparison")
    split_turn = _require_positive_int(
        determinism.get("split_turn"), "determinism.split_turn"
    )
    if any(split_turn >= int(case["turns"]) for case in determinism_cases):
        raise ContractError("determinism.split_turn must precede the end of every case")
    byte_contract = _require_mapping(determinism.get("byte_contract"), "determinism.byte_contract")
    if _require_key(byte_contract, "tolerance", "determinism.byte_contract") is not None:
        raise ContractError("determinism tolerance must be null")

    invariants = _require_mapping(payload.get("invariants"), "invariants")
    epsilon = invariants.get("epsilon")
    if invariants.get("integer_exact") is not True or isinstance(epsilon, bool) or epsilon != 0:
        raise ContractError("invariants must use exact integer accounting and epsilon 0")
    _require_positive_int(invariants.get("resource_milliunits_per_unit"), "resource_milliunits_per_unit")
    _require_positive_int(invariants.get("currency_milliunits_per_unit"), "currency_milliunits_per_unit")
    definitions = invariants.get("definitions")
    if not isinstance(definitions, list) or not definitions:
        raise ContractError("invariant definitions are required")
    definition_ids = {
        str(_require_mapping(definition, "invariant definition").get("id") or "")
        for definition in definitions
    }
    required_definition_ids = {
        "population-ledger",
        "territory-partition",
        "resource-endowment-integrity",
        "local-food-ledger",
        "faction-stockpile-ledger",
        "trade-pairing",
        "treasury-ledger",
    }
    if not required_definition_ids.issubset(definition_ids):
        raise ContractError("all frozen invariant definitions are required")
    causes = invariants.get("allowed_causes")
    if (
        not isinstance(causes, list)
        or not causes
        or len(causes) != len(set(causes))
        or any(not isinstance(cause, str) or not cause for cause in causes)
    ):
        raise ContractError("invariants.allowed_causes must be explicit, unique names")
    if "other" in causes:
        raise ContractError("the open-ended invariant cause 'other' is forbidden")
    sign_rules = _require_mapping(
        invariants.get("cause_sign_rules"), "invariants.cause_sign_rules"
    )
    if not {
        "population-ledger",
        "local-food-ledger",
        "faction-stockpile-ledger",
        "resource-endowment-integrity",
        "treasury-ledger",
    }.issubset(sign_rules):
        raise ContractError("invariants.cause_sign_rules is incomplete")
    required_violation_fields = invariants.get("required_violation_fields")
    if not isinstance(required_violation_fields, list) or not {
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
    }.issubset(set(required_violation_fields)):
        raise ContractError("invariants.required_violation_fields is incomplete")
    invariant_configs = _validate_case_configs(invariants.get("configs"), "invariants.configs")
    declared_turns = _require_positive_int(
        invariants.get("declared_executed_turn_denominator"),
        "invariants.declared_executed_turn_denominator",
    )
    scheduled_turns = len(normalized_seeds) * sum(int(config["turns"]) for config in invariant_configs)
    if declared_turns != scheduled_turns:
        raise ContractError("invariant turn denominator does not match seeds x configured turns")

    performance = _require_mapping(payload.get("performance"), "performance")
    _require_positive_int(performance.get("warmup_turns"), "performance.warmup_turns")
    _require_positive_int(performance.get("repetitions_per_cell"), "performance.repetitions_per_cell")
    _require_positive_int(performance.get("turns_per_repetition"), "performance.turns_per_repetition")
    timing_boundary = _require_mapping(
        performance.get("timing_boundary"), "performance.timing_boundary"
    )
    if timing_boundary.get("elapsed_definition") != (
        "sum of per-successful-turn intervals measured immediately around the normal turn function"
    ):
        raise ContractError("performance timing interval must be frozen explicitly")
    if timing_boundary.get("failed_turn_interval") != "excluded":
        raise ContractError("performance failed-turn interval rule must be declared")
    if timing_boundary.get("active_faction_count_observation") != (
        "excluded-after-each-turn-interval"
    ):
        raise ContractError("active-faction observation must be outside turn timing")
    if _require_key(performance, "runtime_acceptance_ceiling", "performance") is not None:
        raise ContractError("v1 performance is descriptive and has no runtime acceptance ceiling")
    if _require_key(performance, "memory_acceptance_ceiling", "performance") is not None:
        raise ContractError("v1 performance is descriptive and has no memory acceptance ceiling")
    for axis_name, values_name in (
        ("map_scaling_axis", "region_counts"),
        ("faction_scaling_axis", "faction_counts"),
    ):
        axis = _require_mapping(performance.get(axis_name), f"performance.{axis_name}")
        values = axis.get(values_name)
        if not isinstance(values, list) or len(values) < 2 or any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in values
        ):
            raise ContractError(f"performance.{axis_name}.{values_name} must declare positive cells")
        if any(right != left * 2 for left, right in zip(values, values[1:])):
            raise ContractError(
                f"performance.{axis_name}.{values_name} must be adjacent doublings"
            )
    memory = _require_mapping(performance.get("memory"), "performance.memory")
    for field_name in ("num_factions", "turns", "process_repetitions", "sample_every_turns"):
        _require_positive_int(memory.get(field_name), f"performance.memory.{field_name}")
    if not str(memory.get("aggregation") or ""):
        raise ContractError("performance.memory.aggregation must be declared")
    memory_baseline = _require_mapping(
        memory.get("baseline"), "performance.memory.baseline"
    )
    expected_memory_baseline = {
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
    if memory_baseline != expected_memory_baseline:
        raise ContractError(
            "performance.memory.baseline must freeze the post-stabilization-GC boundary"
        )

    narrative = _require_mapping(payload.get("narrative"), "narrative")
    if narrative.get("application_retries") != 0 or narrative.get("sdk_retries") != 0:
        raise ContractError("narrative evaluation must use zero retries")
    _require_positive_int(narrative.get("timeout_seconds"), "narrative.timeout_seconds")
    _require_positive_int(narrative.get("max_output_tokens"), "narrative.max_output_tokens")
    if _require_positive_int(narrative.get("calls_per_case"), "narrative.calls_per_case") != 1:
        raise ContractError("narrative.calls_per_case must equal one")
    if not isinstance(narrative.get("live_enabled"), bool):
        raise ContractError("narrative.live_enabled must be declared as a boolean")
    if not isinstance(narrative.get("store"), bool):
        raise ContractError("narrative.store must be declared as a boolean")
    profiles = narrative.get("profiles")
    if profiles != ["direct"]:
        raise ContractError("v1 narrative accounting declares only the direct profile")
    spend_semantics = _require_mapping(
        narrative.get("spend_authorization_semantics"),
        "narrative.spend_authorization_semantics",
    )
    if spend_semantics.get("type") != "cumulative-post-call-stop-threshold":
        raise ContractError("narrative spend authorization semantics must be frozen explicitly")
    for rule_name in (
        "pre_call_rule",
        "post_call_rule",
        "unknown_accounting_rule",
        "single_call_rule",
    ):
        if not str(spend_semantics.get(rule_name) or ""):
            raise ContractError(
                f"narrative.spend_authorization_semantics.{rule_name} is required"
            )
    if not str(narrative.get("pricing_manifest") or ""):
        raise ContractError("narrative.pricing_manifest is required")

    publication = _require_mapping(payload.get("publication"), "publication")
    if not str(publication.get("output_root") or ""):
        raise ContractError("publication.output_root is required")
    if publication.get("append_only_run_directories") is not True:
        raise ContractError("publication directories must be append-only")
    if publication.get("overwrite_existing_run") is not False:
        raise ContractError("publication must forbid overwriting an existing run")
    if publication.get("publish_failures") is not True:
        raise ContractError("failures must be published")
    if publication.get("replace_failed_seed") is not False:
        raise ContractError("failed seeds must not be replaced")
    if publication.get("retry_failed_measurement") is not False:
        raise ContractError("failed measurements must not be retried")

    exclusions = payload.get("out_of_scope")
    required_exclusions = {
        "seed-sensitivity analysis",
        "calibration toward authored historical outcomes",
        "judgment of narrative quality",
    }
    if not isinstance(exclusions, list) or not required_exclusions.issubset(
        {str(value).lower() for value in exclusions}
    ):
        raise ContractError("the three required out-of-scope declarations are missing")


def load_contract(path: Path | str = DEFAULT_CONTRACT_PATH) -> LoadedContract:
    from src.evaluation.artifacts import sha256_bytes

    resolved = Path(path).resolve()
    raw = resolved.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"invalid UTF-8 JSON contract: {resolved}") from exc
    if not isinstance(payload, dict):
        raise ContractError("contract root must be a JSON object")
    validate_contract(payload)
    return LoadedContract(path=resolved, payload=payload, sha256=sha256_bytes(raw))


def materialize_contract(
    contract: LoadedContract,
    *,
    repository_identity: Mapping[str, Any],
    environment: Mapping[str, Any],
) -> dict[str, Any]:
    """Return the exact per-run contract envelope.

    The committed definitions remain nested unchanged.  Repository and runtime
    identity are observations, never inputs used to alter a metric.
    """

    return {
        "schema": "clashvergence.materialized_contract/1",
        "contract_sha256": contract.sha256,
        "contract": deepcopy(contract.payload),
        "repository": dict(repository_identity),
        "environment": dict(environment),
    }
