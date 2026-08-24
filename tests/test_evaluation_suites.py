from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.evaluation.artifacts import (
    canonical_json_bytes,
    canonical_json_sha256,
    sha256_file,
    write_canonical_json,
)
from src.evaluation.cli import _narrative_cases
from src.evaluation.conservation import (
    _write_canonical_jsonl,
    run_conservation_suite,
)
from src.evaluation.contract import load_contract
from src.evaluation.narrative_suite import run_narrative_accounting_suite
from src.evaluation.performance_suite import (
    _assert_declared_world_size,
    _summarize_memory,
    run_performance_suite,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _workspace():
    return REPOSITORY_ROOT / "reports" / f"evaluation-suite-test-{uuid4().hex}"


def _cases(root: Path, count: int) -> list[dict[str, str]]:
    input_path = root / "input.json"
    input_path.parent.mkdir(parents=True)
    input_path.write_text('{"history":"mechanical observations only"}', encoding="utf-8")
    return [
        {
            "case_id": f"case-{index}",
            "seed": f"seed-{index}",
            "input_path": str(input_path),
        }
        for index in range(1, count + 1)
    ]


def _pricing(root: Path, *, output_rate: str = "6000") -> Path:
    path = root / "pricing.json"
    path.write_text(
        json.dumps(
            {
                "schema": "clashvergence.narrative_pricing/1",
                "currency": "USD",
                "status": "frozen",
                "effective_at": "2026-08-17",
                "source_url": "https://example.test/frozen-pricing",
                "authorized_spend_usd": "10",
                "models": {
                    "test-model": {
                        "uncached_input_usd_per_million_tokens": "0",
                        "cached_input_usd_per_million_tokens": "0",
                        "output_usd_per_million_tokens": output_rate,
                    }
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return path


def _settings(*, live: bool) -> dict:
    settings = dict(load_contract().payload["narrative"])
    settings["live_enabled"] = live
    settings["model"] = "test-model"
    return settings


def _sealed_conservation_source(
    root: Path,
    *,
    contract,
    record_kind: str = "run-of-record",
) -> Path:
    source = root / "sealed-conservation"
    source.mkdir(parents=True)
    eligible = record_kind == "run-of-record"
    repository = {
        "commit": "a" * 40,
        "working_tree": "clean" if eligible else "dirty",
        "dirty_fingerprint": None if eligible else "b" * 64,
        "status_entries": 0 if eligible else 1,
        "run_of_record_eligibility": {
            "eligible": eligible,
            "reasons": [] if eligible else ["working-tree-not-clean"],
        },
    }
    config = {
        "invariants": contract.payload["invariants"],
        "seed_list": list(contract.seed_list),
    }
    config_sha256 = canonical_json_sha256(config)
    run_id = "sealed-conservation-source"
    materialized = {
        "schema": "clashvergence.materialized_contract/1",
        "contract_sha256": contract.sha256,
        "contract": contract.payload,
        "repository": repository,
        "environment": {"python_version": "test"},
        "run": {
            "run_id": run_id,
            "measurement": "conservation",
            "record_kind": record_kind,
            "config_sha256": config_sha256,
        },
    }
    result = {
        "schema": "clashvergence.evaluation_result/1",
        "measurement": "conservation",
        "status": "pass",
        "record_kind": record_kind,
        "contract_sha256": contract.sha256,
        "config_sha256": config_sha256,
        "observations": [],
        "failures": [],
        "denominators": {},
        "ceilings": {},
    }
    write_canonical_json(source / "materialized-contract.json", materialized)
    write_canonical_json(source / "config.json", config)
    write_canonical_json(source / "result.json", result)

    invariant_cases = list(contract.payload["invariants"]["configs"])
    static_case_index = next(
        index
        for index, case in enumerate(invariant_cases, start=1)
        if case["id"] == "static-long-run"
    )
    static_case = invariant_cases[static_case_index - 1]
    for seed_index, seed in enumerate(contract.seed_list, start=1):
        case_dir = source / "raw" / (
            f"case-{static_case_index:02d}-seed-{seed_index:03d}"
        )
        write_canonical_json(
            case_dir / "interpretive_narrative_input.json",
            {"seed": seed, "mechanical_history": []},
        )
        write_canonical_json(
            case_dir / "worker-result.json",
            {
                "case_id": static_case["id"],
                "seed": seed,
                "scheduled_turns": static_case["turns"],
                "completed_audited_turns": static_case["turns"],
                "failure": None,
            },
        )

    artifacts = []
    for path in sorted(candidate for candidate in source.rglob("*") if candidate.is_file()):
        relative = path.relative_to(source).as_posix()
        artifacts.append(
            {
                "path": relative,
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    write_canonical_json(
        source / "artifact-manifest.json",
        {
            "schema": "clashvergence.run_manifest/1",
            "run_id": run_id,
            "contract_sha256": contract.sha256,
            "repository": repository,
            "status": "pass",
            "artifacts": artifacts,
            "failures": [],
        },
    )
    return source


def _refresh_source_manifest_row(source: Path, relative_path: str) -> None:
    manifest_path = source / "artifact-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact_path = source / relative_path
    row = next(item for item in manifest["artifacts"] if item["path"] == relative_path)
    row["bytes"] = artifact_path.stat().st_size
    row["sha256"] = sha256_file(artifact_path)
    write_canonical_json(manifest_path, manifest)


def test_narrative_disabled_profile_never_invokes_executor():
    root = _workspace()
    calls = 0

    def forbidden_executor(_request):
        nonlocal calls
        calls += 1
        raise AssertionError("executor must not run")

    try:
        summary = run_narrative_accounting_suite(
            cases=_cases(root, 1),
            settings=_settings(live=False),
            pricing_manifest_path=REPOSITORY_ROOT
            / "evaluation"
            / "pricing"
            / "openai-unset.json",
            output_dir=root / "output",
            executor=forbidden_executor,
        )
        assert summary["status"] == "blocked"
        assert summary["attempted_operations"] == 0
        assert summary["executor_call_count"] == 0
        assert calls == 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_source_identity_documents_must_match_their_manifest():
    root = _workspace()
    contract = load_contract()
    try:
        source = _sealed_conservation_source(root, contract=contract)
        assert len(
            _narrative_cases(
                contract,
                source,
                allow_diagnostic_source=False,
            )
        ) == len(contract.seed_list)

        result_path = source / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["status"] = "fail"
        write_canonical_json(result_path, result)

        with pytest.raises(ValueError, match=r"hash or byte count mismatch: result\.json"):
            _narrative_cases(
                contract,
                source,
                allow_diagnostic_source=False,
            )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_source_cross_checks_materialized_and_manifest_commit_identity():
    root = _workspace()
    contract = load_contract()
    try:
        source = _sealed_conservation_source(root, contract=contract)
        materialized_path = source / "materialized-contract.json"
        materialized = json.loads(materialized_path.read_text(encoding="utf-8"))
        materialized["repository"]["commit"] = "c" * 40
        write_canonical_json(materialized_path, materialized)
        _refresh_source_manifest_row(source, "materialized-contract.json")

        with pytest.raises(ValueError, match="disagree on repository identity"):
            _narrative_cases(
                contract,
                source,
                allow_diagnostic_source=False,
            )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_live_narrative_forbids_diagnostic_source_even_when_explicitly_allowed():
    root = _workspace()
    contract = load_contract()
    contract.payload["narrative"]["live_enabled"] = True
    try:
        source = _sealed_conservation_source(
            root,
            contract=contract,
            record_kind="dirty-diagnostic",
        )

        with pytest.raises(ValueError, match="requires a run-of-record conservation source"):
            _narrative_cases(
                contract,
                source,
                allow_diagnostic_source=True,
            )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_spend_threshold_is_cumulative_and_suppresses_later_calls():
    root = _workspace()
    calls = 0

    def six_dollar_response(_request):
        nonlocal calls
        calls += 1
        return {
            "output_text": "chronicle",
            "model": "test-model",
            "id": f"response-{calls}",
            "request_id": f"request-{calls}",
            "status": "completed",
            "usage": {
                "input_tokens": 0,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 1000,
                "output_tokens_details": {"reasoning_tokens": 0},
                "total_tokens": 1000,
            },
        }

    try:
        summary = run_narrative_accounting_suite(
            cases=_cases(root, 3),
            settings=_settings(live=True),
            pricing_manifest_path=_pricing(root),
            output_dir=root / "output",
            executor=six_dollar_response,
            pre_external_side_effect=lambda: None,
        )
        assert calls == 2
        assert summary["attempted_operations"] == 2
        assert summary["known_spend_accrued_usd"] == "12"
        assert summary["stopped_for_authorized_spend_threshold"] is True
        assert summary["records"][0]["authorized_spend_exceeded"] is False
        assert summary["records"][1]["authorized_spend_exceeded"] is True
        assert not (root / "output" / "case-003").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_narrative_unknown_usage_stops_before_the_next_call():
    root = _workspace()
    calls = 0

    def response_without_usage(_request):
        nonlocal calls
        calls += 1
        return {
            "output_text": "chronicle",
            "model": "test-model",
            "id": "response-1",
            "status": "completed",
            "usage": None,
        }

    try:
        summary = run_narrative_accounting_suite(
            cases=_cases(root, 2),
            settings=_settings(live=True),
            pricing_manifest_path=_pricing(root),
            output_dir=root / "output",
            executor=response_without_usage,
            pre_external_side_effect=lambda: None,
        )
        assert calls == 1
        assert summary["attempted_operations"] == 1
        assert summary["failed_accounting_operations"] == 1
        assert summary["stopped_for_unpriced_accounting"] is True
        assert not (root / "output" / "case-002").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_performance_guard_rejects_a_mislabeled_scaling_cell():
    world = SimpleNamespace(
        regions={str(index): object() for index in range(23)},
        factions={name: object() for name in ("a", "b", "c", "d")},
    )
    case = {
        "num_factions": 4,
        "map_generation_config": {"region_count": 24},
    }

    with pytest.raises(RuntimeError, match="world-size mismatch"):
        _assert_declared_world_size(
            world,
            case=case,
            axis="map_size",
            scale_value=24,
        )


def test_memory_medians_publish_each_observed_denominator():
    records = [
        {
            "status": "completed",
            "observed_peak_rss_bytes": 100 + offset,
            "peak_minus_baseline_bytes": 50 + offset,
            "ending_minus_baseline_bytes": 20 + offset,
            "tracemalloc_peak_bytes": 80 + offset,
            "retained_growth_slope_bytes_per_turn": slope,
        }
        for offset, slope in ((0, 2.0), (20, None), (10, 4.0))
    ]

    summary = _summarize_memory(records, expected_repetitions=3)

    assert summary["median_peak_rss_bytes"] == 110
    assert summary["memory_median_denominator_completed_repetitions"] == 3
    assert summary["median_retained_growth_slope_bytes_per_turn"] == 3.0
    assert summary["growth_slope_median_denominator_reported_slopes"] == 2


def _assert_suite_spec_digest_is_propagated(output: Path) -> None:
    suite_spec = json.loads((output / "suite-spec.json").read_text(encoding="utf-8"))
    digest = suite_spec.pop("suite_spec_sha256")
    assert digest == canonical_json_sha256(suite_spec)
    assert "config_sha256" not in suite_spec

    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["suite_spec_sha256"] == digest
    assert "config_sha256" not in summary

    worker_specs = sorted(output.glob("*/worker-spec.json"))
    worker_results = sorted(output.glob("*/worker-result.json"))
    assert worker_specs
    assert len(worker_results) == len(worker_specs)
    assert all(
        json.loads(path.read_text(encoding="utf-8"))["suite_spec_sha256"] == digest
        for path in [*worker_specs, *worker_results]
    )


def test_canonical_jsonl_writer_streams_each_row_in_exact_order(monkeypatch):
    class GuardedSink:
        def __init__(self) -> None:
            self.writes: list[bytes] = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback) -> None:
            return None

        def write(self, value: bytes) -> int:
            self.writes.append(value)
            return len(value)

    sink = GuardedSink()
    rows = [
        {"index": 1, "label": "first"},
        {"index": 2, "label": "second"},
        {"index": 3, "label": "third"},
    ]

    def guarded_rows():
        for index, row in enumerate(rows):
            assert len(sink.writes) == index
            yield row

    def open_sink(path, mode):
        assert path.name == "unused.jsonl.partial"
        assert mode == "xb"
        return sink

    monkeypatch.setattr(Path, "exists", lambda path: False)
    monkeypatch.setattr(Path, "open", open_sink)
    monkeypatch.setattr(Path, "replace", lambda path, destination: destination)

    _write_canonical_jsonl(Path("unused.jsonl"), guarded_rows())

    assert sink.writes == [canonical_json_bytes(row) for row in rows]


def test_canonical_jsonl_writer_preserves_exact_bytes_and_empty_output():
    root = _workspace()
    records_path = root / "records.jsonl"
    empty_path = root / "empty.jsonl"
    try:
        _write_canonical_jsonl(
            records_path,
            [
                {"z": "café", "a": None},
                {"nested": {"b": 2, "a": 1}},
            ],
        )
        _write_canonical_jsonl(empty_path, [])

        assert records_path.read_bytes() == (
            b'{"a":null,"z":"caf\\u00e9"}\n'
            b'{"nested":{"a":1,"b":2}}\n'
        )
        assert empty_path.read_bytes() == b""
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_canonical_jsonl_writer_does_not_publish_partial_output():
    root = _workspace()
    destination = root / "records.jsonl"
    staging = destination.with_name(f"{destination.name}.partial")

    def failing_rows():
        yield {"index": 1}
        raise RuntimeError("injected serialization failure")

    try:
        with pytest.raises(RuntimeError, match="injected serialization failure"):
            _write_canonical_jsonl(destination, failing_rows())

        assert not destination.exists()
        assert not staging.exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_canonical_jsonl_writer_refuses_to_replace_existing_output():
    root = _workspace()
    destination = root / "records.jsonl"
    try:
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"published-evidence\n")

        with pytest.raises(FileExistsError, match="destination already exists"):
            _write_canonical_jsonl(destination, [{"replacement": True}])

        assert destination.read_bytes() == b"published-evidence\n"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_conservation_suite_uses_a_distinct_suite_spec_digest():
    root = _workspace()
    output = root / "conservation"
    try:
        summary = run_conservation_suite(
            cases=[
                {
                    "id": "digest-smoke",
                    "map_name": "thirteen_region_ring",
                    "map_file": None,
                    "num_factions": 4,
                    "turns": 1,
                    "randomize_order": True,
                    "map_generation_config": None,
                }
            ],
            seed_list=["suite-digest"],
            output_dir=output,
            repository_root=REPOSITORY_ROOT,
        )

        assert summary["status"] == "pass"
        _assert_suite_spec_digest_is_propagated(output)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_performance_suite_uses_a_distinct_suite_spec_digest():
    root = _workspace()
    output = root / "performance"
    settings = deepcopy(load_contract().payload["performance"])
    settings["warmup_turns"] = 0
    settings["turns_per_repetition"] = 1
    settings["repetitions_per_cell"] = 1
    settings["map_scaling_axis"]["region_counts"] = [24, 48]
    settings["map_scaling_axis"]["fixed_faction_count"] = 2
    settings["faction_scaling_axis"]["faction_counts"] = [2, 4]
    settings["faction_scaling_axis"]["fixed_region_count"] = 24
    settings["memory"]["turns"] = 1
    settings["memory"]["process_repetitions"] = 1
    settings["memory"]["sample_every_turns"] = 1
    try:
        summary = run_performance_suite(
            config=settings,
            output_dir=output,
            repository_root=REPOSITORY_ROOT,
        )

        assert summary["status"] == "complete"
        _assert_suite_spec_digest_is_propagated(output)
    finally:
        shutil.rmtree(root, ignore_errors=True)
