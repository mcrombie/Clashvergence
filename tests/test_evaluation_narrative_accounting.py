"""Plain language:
    Protect the behavior of narrative evaluation costs.

Technical role:
    Exercise usage accounting, failures and attempts with controlled inputs through
    regression cases.
"""

from contextlib import contextmanager
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
import unittest
from uuid import uuid4

from src.evaluation.narrative_accounting import (
    BillableOperation,
    NarrativeAccountingError,
    NarrativeProviderResult,
    NarrativeRequest,
    ProviderCallFailure,
    execute_narrative_once,
    load_pricing_manifest,
    normalize_token_usage,
    summarize_narrative_operations,
)


class _Clock:
    def __init__(self, *values: float):
        self._values = iter(values)

    def __call__(self) -> float:
        return next(self._values)


@contextmanager
def _temporary_directory():
    root = Path(__file__).parent / ".tmp_evaluation_narrative_accounting"
    root.mkdir(exist_ok=True)
    directory = root / uuid4().hex
    directory.mkdir()
    try:
        yield str(directory)
    finally:
        shutil.rmtree(directory, ignore_errors=True)
        try:
            root.rmdir()
        except OSError:
            pass


def _write_manifest(
    directory: Path,
    *,
    status: str = "frozen",
    models=None,
):
    manifest = {
        "schema": "clashvergence.narrative_pricing/1",
        "currency": "USD",
        "status": status,
        "effective_at": "2026-08-17" if status == "frozen" else None,
        "source_url": "https://example.test/pricing" if status == "frozen" else None,
        "authorized_spend_usd": "10.00" if status == "frozen" else None,
        "models": models
        if models is not None
        else {
            "test-model": {
                "uncached_input_usd_per_million_tokens": "2.00",
                "cached_input_usd_per_million_tokens": "1.00",
                "output_usd_per_million_tokens": "4.00",
            }
        },
        "operations": {
            "embedding:test": {
                "unit": "request",
                "usd_per_unit": "0.10",
            }
        },
    }
    path = directory / "pricing.json"
    path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return path


def _request(output_path: Path, **changes) -> NarrativeRequest:
    fields = {
        "operation_id": "chronicle-1",
        "case_id": "static-long-run-clash-eval-0001",
        "seed": "clash-eval-0001",
        "profile_id": "direct",
        "input_sha256": "a" * 64,
        "requested_model": "test-model",
        "settings": {"temperature": 0.45, "max_output_tokens": 4200},
        "timeout_seconds": 180.0,
        "provider_input": [{"role": "user", "content": "history"}],
        "output_path": output_path,
        "application_retries": 0,
        "sdk_retries": 0,
    }
    fields.update(changes)
    return NarrativeRequest(**fields)


def _usage():
    return {
        "input_tokens": 1_000_000,
        "input_tokens_details": {"cached_tokens": 250_000},
        "output_tokens": 500_000,
        "output_tokens_details": {"reasoning_tokens": 100_000},
        "total_tokens": 1_500_000,
    }


class NarrativeAccountingTests(unittest.TestCase):
    def test_manifest_is_hashed_and_decimal_rates_are_exact(self):
        with _temporary_directory() as temp_dir:
            path = _write_manifest(Path(temp_dir))
            raw = path.read_bytes()
            manifest = load_pricing_manifest(path)

        self.assertEqual(manifest.sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(
            manifest.models["test-model"].output_usd_per_million_tokens,
            Decimal("4.00"),
        )
        self.assertTrue(manifest.ready_for_billable_execution)

    def test_numeric_json_rates_are_rejected_to_avoid_float_accounting(self):
        with _temporary_directory() as temp_dir:
            path = _write_manifest(
                Path(temp_dir),
                models={
                    "bad": {
                        "uncached_input_usd_per_million_tokens": 2.0,
                        "cached_input_usd_per_million_tokens": "1",
                        "output_usd_per_million_tokens": "4",
                    }
                },
            )
            with self.assertRaises(NarrativeAccountingError):
                load_pricing_manifest(path)

    def test_nested_usage_is_normalized_without_double_counting_reasoning(self):
        usage = normalize_token_usage(_usage())
        self.assertEqual(usage.cached_input_tokens, 250_000)
        self.assertEqual(usage.reasoning_tokens, 100_000)
        self.assertEqual(usage.to_record()["uncached_input_tokens"], 750_000)

    def test_executor_is_called_once_and_success_persists_and_prices_output(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            output_path = directory / "chronicle.txt"
            calls = 0

            def executor(request):
                nonlocal calls
                calls += 1
                self.assertEqual(request.sdk_retries, 0)
                return NarrativeProviderResult(
                    text="A strictly accounted chronicle.\n",
                    returned_model="test-model",
                    response_id="resp_123",
                    status="completed",
                    usage=_usage(),
                    billable_operations=(
                        BillableOperation(
                            "embedding:test",
                            "request",
                            Decimal("2"),
                        ),
                    ),
                    provider_request_id="req_123",
                )

            record = execute_narrative_once(
                executor,
                request=_request(output_path),
                pricing_manifest=manifest,
                clock=_Clock(10.0, 10.25, 10.5),
            )

            self.assertEqual(calls, 1)
            self.assertEqual(record.executor_call_count, 1)
            self.assertEqual(record.provider_request_id, "req_123")
            self.assertEqual(record.outcome, "generated")
            self.assertEqual(record.provider_elapsed_seconds, 0.25)
            self.assertEqual(record.end_to_end_elapsed_seconds, 0.5)
            self.assertEqual(record.output_byte_count, len(output_path.read_bytes()))
            self.assertEqual(record.output_sha256, hashlib.sha256(output_path.read_bytes()).hexdigest())
            # 750k*2/million + 250k*1/million + 500k*4/million + 2*0.10
            self.assertEqual(record.cost.cost_usd, Decimal("3.95000"))
            self.assertFalse(record.cost.unpriced)
            serialized = record.to_record()
            self.assertEqual(serialized["case_id"], "static-long-run-clash-eval-0001")
            self.assertEqual(serialized["seed"], "clash-eval-0001")
            self.assertEqual(serialized["status"], "complete")
            self.assertEqual(serialized["wall_clock_seconds"], 0.25)
            self.assertEqual(serialized["input_tokens"], 1_000_000)
            json.dumps(serialized)

    def test_failed_provider_usage_is_still_billed_and_never_retried(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            calls = 0

            def executor(_request):
                nonlocal calls
                calls += 1
                raise ProviderCallFailure(
                    "provider timed out after accepting the request",
                    failure_code="provider_timeout",
                    returned_model="test-model",
                    response_id="resp_failed",
                    provider_status="failed",
                    usage={
                        "input_tokens": 1_000_000,
                        "cached_input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 1_000_000,
                    },
                )

            record = execute_narrative_once(
                executor,
                request=_request(directory / "never-created.txt"),
                pricing_manifest=manifest,
                clock=_Clock(1.0, 2.0, 2.25),
            )

            self.assertEqual(calls, 1)
            self.assertEqual(record.outcome, "failed")
            self.assertEqual(record.failure_code, "provider_timeout")
            self.assertEqual(record.cost.cost_usd, Decimal("2.00"))
            self.assertEqual(record.accounting_status, "complete")
            self.assertFalse((directory / "never-created.txt").exists())

            summary = summarize_narrative_operations(
                [record], planned_attempts=1
            )
            self.assertEqual(summary.failed_operations, 1)
            self.assertEqual(summary.complete_accounting_operations, 1)
            self.assertEqual(summary.failed_accounting_operations, 0)

    def test_failed_provider_without_usage_is_failed_accounting(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))

            def executor(_request):
                raise ProviderCallFailure(
                    "provider failed without returning usage",
                    failure_code="provider_error",
                    returned_model="test-model",
                    response_id="resp_failed_without_usage",
                    provider_status="failed",
                    usage=None,
                )

            record = execute_narrative_once(
                executor,
                request=_request(directory / "never-created.txt"),
                pricing_manifest=manifest,
                clock=_Clock(1.0, 2.0, 2.25),
            )

            self.assertEqual(record.outcome, "failed")
            self.assertEqual(record.accounting_status, "failed-accounting")
            self.assertTrue(record.cost.unpriced)
            self.assertIsNone(record.cost.cost_usd)

            summary = summarize_narrative_operations(
                [record], planned_attempts=1
            )
            self.assertEqual(summary.failed_operations, 1)
            self.assertEqual(summary.complete_accounting_operations, 0)
            self.assertEqual(summary.failed_accounting_operations, 1)

    def test_unknown_returned_model_is_unpriced_not_zero(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            record = execute_narrative_once(
                lambda _request: NarrativeProviderResult(
                    text="Text",
                    returned_model="new-model-version",
                    response_id="resp_new",
                    status="completed",
                    usage=_usage(),
                ),
                request=_request(directory / "chronicle.txt"),
                pricing_manifest=manifest,
                clock=_Clock(0.0, 0.1, 0.2),
            )

            self.assertEqual(record.outcome, "generated")
            self.assertTrue(record.cost.unpriced)
            self.assertIsNone(record.cost.cost_usd)
            self.assertEqual(record.accounting_status, "failed-accounting")
            self.assertIn(
                "returned_model_not_in_pricing_manifest:new-model-version",
                record.cost.unpriced_reasons,
            )

    def test_owner_input_required_manifest_blocks_billable_executor_before_call(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(
                _write_manifest(directory, status="owner-input-required", models={})
            )
            calls = 0

            def executor(_request):
                nonlocal calls
                calls += 1

            with self.assertRaises(NarrativeAccountingError):
                execute_narrative_once(
                    executor,
                    request=_request(directory / "chronicle.txt"),
                    pricing_manifest=manifest,
                )
            self.assertEqual(calls, 0)

    def test_unpriced_requested_model_is_blocked_before_executor_call(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            calls = 0

            def executor(_request):
                nonlocal calls
                calls += 1

            with self.assertRaises(NarrativeAccountingError):
                execute_narrative_once(
                    executor,
                    request=_request(
                        directory / "chronicle.txt",
                        requested_model="not-in-manifest",
                    ),
                    pricing_manifest=manifest,
                )
            self.assertEqual(calls, 0)

    def test_missing_usage_keeps_chronicle_but_fails_accounting(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            record = execute_narrative_once(
                lambda _request: {
                    "output_text": "Persisted despite missing usage",
                    "model": "test-model",
                    "id": "resp_missing_usage",
                    "_request_id": "req_missing_usage",
                    "status": "completed",
                    "usage": None,
                },
                request=_request(directory / "chronicle.txt"),
                pricing_manifest=manifest,
                clock=_Clock(0.0, 0.1, 0.2),
            )

            self.assertEqual(record.outcome, "generated")
            self.assertEqual(record.accounting_status, "failed-accounting")
            self.assertEqual(record.error_type, "missing_provider_usage")
            self.assertEqual(record.provider_request_id, "req_missing_usage")
            self.assertIsNone(record.cost.cost_usd)
            self.assertTrue((directory / "chronicle.txt").exists())

    def test_nonzero_retry_declaration_is_rejected(self):
        with _temporary_directory() as temp_dir:
            with self.assertRaises(NarrativeAccountingError):
                _request(Path(temp_dir) / "chronicle.txt", sdk_retries=1)

    def test_summary_keeps_known_subtotal_but_total_is_null_if_any_call_unpriced(self):
        with _temporary_directory() as temp_dir:
            directory = Path(temp_dir)
            manifest = load_pricing_manifest(_write_manifest(directory))
            priced = execute_narrative_once(
                lambda _request: NarrativeProviderResult(
                    "one", "test-model", "r1", "completed", _usage()
                ),
                request=_request(directory / "one.txt"),
                pricing_manifest=manifest,
                clock=_Clock(0.0, 0.1, 0.2),
            )
            unpriced = execute_narrative_once(
                lambda _request: NarrativeProviderResult(
                    "two", "unknown", "r2", "completed", _usage()
                ),
                request=_request(
                    directory / "two.txt",
                    operation_id="chronicle-2",
                ),
                pricing_manifest=manifest,
                clock=_Clock(1.0, 1.1, 1.2),
            )

            summary = summarize_narrative_operations(
                [priced, unpriced], planned_attempts=5
            )

            self.assertEqual(summary.attempted_operations, 2)
            self.assertEqual(summary.successful_chronicles, 2)
            self.assertEqual(summary.unpriced_operations, 1)
            self.assertEqual(summary.known_priced_cost_usd, Decimal("3.75000"))
            self.assertIsNone(summary.total_cost_usd)
            self.assertEqual(summary.input_tokens_reporting_operations, 2)


if __name__ == "__main__":
    unittest.main()
