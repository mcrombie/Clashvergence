"""Plain language:
    Keep a record of attempts, usage and cost in narrative evaluations.

Technical role:
    Account for individual requests and responses with explicit token prices and
    failure handling.

No-retry narrative generation accounting for evaluation runs.

This module contains no OpenAI import and makes no network call by itself.  A
caller supplies one executor, which is invoked exactly once.  Provider usage,
latencies, persisted output hashes, and frozen-manifest costs are recorded even
when the operation fails.  Nothing here evaluates the quality of prose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any, Callable, Iterable, Mapping


PRICING_SCHEMA = "clashvergence.narrative_pricing/1"
OPERATION_SCHEMA = "clashvergence.narrative-operation/1"
SUMMARY_SCHEMA = "clashvergence.narrative-summary/1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DECIMAL_STRING_RE = re.compile(r"^(?:0|[0-9]+)(?:\.[0-9]+)?$")
_SUCCESS_STATUSES = frozenset({"completed", "succeeded", "success"})


class NarrativeAccountingError(ValueError):
    """Raised when accounting inputs violate the frozen contract."""


class ProviderCallFailure(RuntimeError):
    """A provider failure that can still carry billable usage metadata."""

    def __init__(
        self,
        message: str,
        *,
        failure_code: str = "provider_error",
        returned_model: str | None = None,
        provider_request_id: str | None = None,
        response_id: str | None = None,
        provider_status: str | None = None,
        usage: Any = None,
        billable_operations: Iterable["BillableOperation"] = (),
    ) -> None:
        super().__init__(message)
        self.failure_code = failure_code
        self.returned_model = returned_model
        self.provider_request_id = provider_request_id
        self.response_id = response_id
        self.provider_status = provider_status
        self.usage = usage
        self.billable_operations = tuple(billable_operations)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def _decimal_string(value: Any, *, field_name: str, allow_zero: bool = True) -> Decimal:
    if not isinstance(value, str) or not _DECIMAL_STRING_RE.fullmatch(value):
        raise NarrativeAccountingError(
            f"{field_name} must be a nonnegative plain decimal string"
        )
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise NarrativeAccountingError(f"{field_name} is not a finite decimal") from exc
    if not parsed.is_finite() or parsed < 0 or (not allow_zero and parsed == 0):
        qualifier = "positive" if not allow_zero else "nonnegative"
        raise NarrativeAccountingError(f"{field_name} must be a finite {qualifier} decimal")
    return parsed


def decimal_to_json(value: Decimal) -> str:
    """Serialize exact dollars without a binary-float round trip."""

    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


@dataclass(frozen=True)
class TokenPrice:
    uncached_input_usd_per_million_tokens: Decimal
    cached_input_usd_per_million_tokens: Decimal
    output_usd_per_million_tokens: Decimal


@dataclass(frozen=True)
class OperationPrice:
    unit: str
    usd_per_unit: Decimal


@dataclass(frozen=True)
class PricingManifest:
    source_path: Path
    sha256: str
    schema: str
    currency: str
    status: str
    effective_at: str | None
    source_url: str | None
    authorized_spend_usd: Decimal | None
    models: Mapping[str, TokenPrice]
    operations: Mapping[str, OperationPrice]

    @property
    def ready_for_billable_execution(self) -> bool:
        return (
            self.status == "frozen"
            and self.effective_at is not None
            and self.source_url is not None
            and self.authorized_spend_usd is not None
            and self.authorized_spend_usd > 0
        )


def load_pricing_manifest(path: str | Path) -> PricingManifest:
    """Load and hash the exact frozen pricing bytes.

    Rate values and the authorized spend threshold must be JSON strings so dollar
    arithmetic never passes through a binary float.  The checked-in
    ``owner-input-required`` template is loadable, but is not ready to authorize
    an externally billable executor.
    """

    source_path = Path(path)
    raw = source_path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NarrativeAccountingError("pricing manifest must be valid UTF-8 JSON") from exc
    if not isinstance(data, dict):
        raise NarrativeAccountingError("pricing manifest root must be an object")
    if data.get("schema") != PRICING_SCHEMA:
        raise NarrativeAccountingError(
            f"pricing manifest schema must be {PRICING_SCHEMA!r}"
        )
    if data.get("currency") != "USD":
        raise NarrativeAccountingError("only exact USD accounting is supported")
    status = data.get("status")
    if status not in {"owner-input-required", "frozen"}:
        raise NarrativeAccountingError(
            "pricing manifest status must be 'owner-input-required' or 'frozen'"
        )

    effective_at = data.get("effective_at")
    if effective_at is not None:
        if not isinstance(effective_at, str) or not effective_at:
            raise NarrativeAccountingError("effective_at must be null or a nonempty ISO-8601 string")
        try:
            datetime.fromisoformat(effective_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise NarrativeAccountingError("effective_at must be an ISO-8601 date or timestamp") from exc
    source_url = data.get("source_url")
    if source_url is not None and (
        not isinstance(source_url, str) or not source_url.startswith("https://")
    ):
        raise NarrativeAccountingError("source_url must be null or an HTTPS URL")

    ceiling_raw = data.get("authorized_spend_usd")
    ceiling = (
        None
        if ceiling_raw is None
        else _decimal_string(
            ceiling_raw,
            field_name="authorized_spend_usd",
            allow_zero=False,
        )
    )

    models_raw = data.get("models")
    if not isinstance(models_raw, dict):
        raise NarrativeAccountingError("models must be an object")
    models: dict[str, TokenPrice] = {}
    for model, row in models_raw.items():
        if not isinstance(model, str) or not model or not isinstance(row, dict):
            raise NarrativeAccountingError("every model price must be a named object")
        models[model] = TokenPrice(
            uncached_input_usd_per_million_tokens=_decimal_string(
                row.get("uncached_input_usd_per_million_tokens"),
                field_name=f"models.{model}.uncached_input_usd_per_million_tokens",
            ),
            cached_input_usd_per_million_tokens=_decimal_string(
                row.get("cached_input_usd_per_million_tokens"),
                field_name=f"models.{model}.cached_input_usd_per_million_tokens",
            ),
            output_usd_per_million_tokens=_decimal_string(
                row.get("output_usd_per_million_tokens"),
                field_name=f"models.{model}.output_usd_per_million_tokens",
            ),
        )

    operations_raw = data.get("operations", {})
    if not isinstance(operations_raw, dict):
        raise NarrativeAccountingError("operations must be an object when present")
    operations: dict[str, OperationPrice] = {}
    for price_key, row in operations_raw.items():
        if not isinstance(price_key, str) or not price_key or not isinstance(row, dict):
            raise NarrativeAccountingError("every operation price must be a named object")
        unit = row.get("unit")
        if not isinstance(unit, str) or not unit:
            raise NarrativeAccountingError(f"operations.{price_key}.unit must be nonempty")
        operations[price_key] = OperationPrice(
            unit=unit,
            usd_per_unit=_decimal_string(
                row.get("usd_per_unit"),
                field_name=f"operations.{price_key}.usd_per_unit",
            ),
        )

    if status == "frozen":
        if effective_at is None or source_url is None or ceiling is None:
            raise NarrativeAccountingError(
                "a frozen pricing manifest requires effective_at, source_url, and authorized_spend_usd"
            )

    return PricingManifest(
        source_path=source_path,
        sha256=sha256_bytes(raw),
        schema=PRICING_SCHEMA,
        currency="USD",
        status=status,
        effective_at=effective_at,
        source_url=source_url,
        authorized_spend_usd=ceiling,
        models=models,
        operations=operations,
    )


def _object_value(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return decimal_to_json(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return _json_safe(model_dump())
    if hasattr(value, "__dict__"):
        return _json_safe(vars(value))
    return repr(value)


def _optional_token_count(value: Any, *, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise NarrativeAccountingError(f"provider usage {name} must be a nonnegative integer")
    return value


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    total_tokens: int | None
    raw: Any

    @property
    def complete_for_token_pricing(self) -> bool:
        return (
            self.input_tokens is not None
            and self.cached_input_tokens is not None
            and self.output_tokens is not None
        )

    def to_record(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "uncached_input_tokens": (
                self.input_tokens - self.cached_input_tokens
                if self.input_tokens is not None and self.cached_input_tokens is not None
                else None
            ),
            "output_tokens": self.output_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "total_tokens": self.total_tokens,
            "raw_provider_usage": self.raw,
            "reasoning_tokens_billing_note": (
                "reported separately; never added again when included in output_tokens"
            ),
        }


def normalize_token_usage(raw_usage: Any) -> TokenUsage:
    """Normalize Responses-style dicts or SDK objects without inventing tokens."""

    if raw_usage is None:
        return TokenUsage(None, None, None, None, None, None)
    input_details = _object_value(raw_usage, "input_tokens_details")
    output_details = _object_value(raw_usage, "output_tokens_details")
    cached = _object_value(raw_usage, "cached_input_tokens")
    if cached is None:
        cached = _object_value(raw_usage, "cached_tokens")
    if cached is None and input_details is not None:
        cached = _object_value(input_details, "cached_tokens")
    reasoning = _object_value(raw_usage, "reasoning_tokens")
    if reasoning is None and output_details is not None:
        reasoning = _object_value(output_details, "reasoning_tokens")

    usage = TokenUsage(
        input_tokens=_optional_token_count(
            _object_value(raw_usage, "input_tokens"), name="input_tokens"
        ),
        cached_input_tokens=_optional_token_count(cached, name="cached_input_tokens"),
        output_tokens=_optional_token_count(
            _object_value(raw_usage, "output_tokens"), name="output_tokens"
        ),
        reasoning_tokens=_optional_token_count(reasoning, name="reasoning_tokens"),
        total_tokens=_optional_token_count(
            _object_value(raw_usage, "total_tokens"), name="total_tokens"
        ),
        raw=_json_safe(raw_usage),
    )
    if (
        usage.input_tokens is not None
        and usage.cached_input_tokens is not None
        and usage.cached_input_tokens > usage.input_tokens
    ):
        raise NarrativeAccountingError("cached_input_tokens exceeds input_tokens")
    return usage


@dataclass(frozen=True)
class BillableOperation:
    """A separately priced tool, embedding, or setup operation."""

    price_key: str
    unit: str
    quantity: Decimal
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.price_key or not self.unit:
            raise NarrativeAccountingError("billable operation price_key and unit are required")
        if not self.quantity.is_finite() or self.quantity < 0:
            raise NarrativeAccountingError("billable operation quantity must be finite and nonnegative")

    def to_record(self) -> dict[str, Any]:
        return {
            "price_key": self.price_key,
            "unit": self.unit,
            "quantity": decimal_to_json(self.quantity),
            "metadata": _json_safe(self.metadata),
        }


@dataclass(frozen=True)
class CostCalculation:
    cost_usd: Decimal | None
    known_priced_subtotal_usd: Decimal
    unpriced: bool
    unpriced_reasons: tuple[str, ...]
    breakdown: tuple[Mapping[str, Any], ...]

    def to_record(self) -> dict[str, Any]:
        return {
            "cost_usd": decimal_to_json(self.cost_usd) if self.cost_usd is not None else None,
            "known_priced_subtotal_usd": decimal_to_json(self.known_priced_subtotal_usd),
            "unpriced": self.unpriced,
            "unpriced_reasons": list(self.unpriced_reasons),
            "breakdown": [_json_safe(row) for row in self.breakdown],
        }


def calculate_cost(
    *,
    usage: TokenUsage,
    returned_model: str | None,
    manifest: PricingManifest,
    billable_operations: Iterable[BillableOperation] = (),
) -> CostCalculation:
    """Calculate exact Decimal cost from provider-reported quantities only."""

    subtotal = Decimal("0")
    reasons: list[str] = []
    breakdown: list[Mapping[str, Any]] = []
    model_price = manifest.models.get(returned_model) if returned_model is not None else None
    if returned_model is None:
        reasons.append("returned_model_not_reported")
    elif model_price is None:
        reasons.append(f"returned_model_not_in_pricing_manifest:{returned_model}")
    if not usage.complete_for_token_pricing:
        reasons.append("provider_token_usage_incomplete")

    if model_price is not None and usage.complete_for_token_pricing:
        assert usage.input_tokens is not None
        assert usage.cached_input_tokens is not None
        assert usage.output_tokens is not None
        uncached_tokens = usage.input_tokens - usage.cached_input_tokens
        million = Decimal(1_000_000)
        components = (
            (
                "uncached_input",
                uncached_tokens,
                model_price.uncached_input_usd_per_million_tokens,
            ),
            (
                "cached_input",
                usage.cached_input_tokens,
                model_price.cached_input_usd_per_million_tokens,
            ),
            ("output", usage.output_tokens, model_price.output_usd_per_million_tokens),
        )
        for category, tokens, rate in components:
            component_cost = Decimal(tokens) * rate / million
            subtotal += component_cost
            breakdown.append(
                {
                    "category": category,
                    "quantity_tokens": tokens,
                    "rate_usd_per_million_tokens": decimal_to_json(rate),
                    "denominator_tokens": 1_000_000,
                    "cost_usd": decimal_to_json(component_cost),
                }
            )

    for operation in billable_operations:
        operation_price = manifest.operations.get(operation.price_key)
        if operation_price is None:
            reasons.append(f"operation_not_in_pricing_manifest:{operation.price_key}")
            continue
        if operation_price.unit != operation.unit:
            reasons.append(
                f"operation_unit_mismatch:{operation.price_key}:"
                f"expected={operation_price.unit}:observed={operation.unit}"
            )
            continue
        component_cost = operation.quantity * operation_price.usd_per_unit
        subtotal += component_cost
        breakdown.append(
            {
                "category": "separately_priced_operation",
                "price_key": operation.price_key,
                "quantity": decimal_to_json(operation.quantity),
                "unit": operation.unit,
                "rate_usd_per_unit": decimal_to_json(operation_price.usd_per_unit),
                "cost_usd": decimal_to_json(component_cost),
            }
        )

    return CostCalculation(
        cost_usd=None if reasons else subtotal,
        known_priced_subtotal_usd=subtotal,
        unpriced=bool(reasons),
        unpriced_reasons=tuple(reasons),
        breakdown=tuple(breakdown),
    )


@dataclass(frozen=True)
class NarrativeRequest:
    operation_id: str
    case_id: str
    seed: str
    profile_id: str
    input_sha256: str
    requested_model: str
    settings: Mapping[str, Any]
    timeout_seconds: float
    provider_input: Any
    output_path: Path
    application_retries: int = 0
    sdk_retries: int = 0
    external_api_billable: bool = True
    setup_metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            not self.operation_id
            or not self.case_id
            or not self.seed
            or not self.profile_id
            or not self.requested_model
        ):
            raise NarrativeAccountingError(
                "operation, case, seed, profile, and requested model are required"
            )
        if not _SHA256_RE.fullmatch(self.input_sha256):
            raise NarrativeAccountingError("input_sha256 must be a lowercase SHA-256 digest")
        if self.timeout_seconds <= 0:
            raise NarrativeAccountingError("timeout_seconds must be positive")
        if self.application_retries != 0 or self.sdk_retries != 0:
            raise NarrativeAccountingError("narrative evaluation requires zero retries at every layer")
        if not isinstance(self.output_path, Path):
            object.__setattr__(self, "output_path", Path(self.output_path))


@dataclass(frozen=True)
class NarrativeProviderResult:
    text: str | None
    returned_model: str | None
    response_id: str | None
    status: str | None
    usage: Any
    billable_operations: tuple[BillableOperation, ...] = ()
    provider_request_id: str | None = None


def _extract_output_text(response: Any) -> str | None:
    direct = _object_value(response, "output_text")
    if isinstance(direct, str):
        return direct
    collected: list[str] = []
    output = _object_value(response, "output") or []
    for output_item in output:
        for content_item in (_object_value(output_item, "content") or []):
            text = _object_value(content_item, "text")
            if isinstance(text, str):
                collected.append(text)
    return "\n".join(collected) if collected else None


def normalize_provider_result(response: Any) -> NarrativeProviderResult:
    """Adapt a declared result, a mapping, or a Responses-style SDK object."""

    if isinstance(response, NarrativeProviderResult):
        return response
    operations = _object_value(response, "billable_operations") or ()
    if any(not isinstance(operation, BillableOperation) for operation in operations):
        raise NarrativeAccountingError(
            "billable_operations must contain BillableOperation instances"
        )
    return NarrativeProviderResult(
        text=_extract_output_text(response),
        returned_model=_object_value(response, "model"),
        response_id=_object_value(response, "id"),
        status=_object_value(response, "status"),
        usage=_object_value(response, "usage"),
        billable_operations=tuple(operations),
        provider_request_id=(
            _object_value(response, "_request_id")
            or _object_value(response, "request_id")
        ),
    )


@dataclass(frozen=True)
class NarrativeOperationRecord:
    operation_id: str
    case_id: str
    seed: str
    profile_id: str
    input_sha256: str
    requested_model: str
    returned_model: str | None
    settings: Mapping[str, Any]
    timeout_seconds: float
    application_retries: int
    sdk_retries: int
    executor_call_count: int
    provider_request_id: str | None
    response_id: str | None
    provider_status: str | None
    outcome: str
    failure_code: str | None
    failure_message: str | None
    provider_elapsed_seconds: float
    end_to_end_elapsed_seconds: float
    output_path: str
    output_byte_count: int | None
    output_sha256: str | None
    usage: TokenUsage
    usage_normalization_error: str | None
    billable_operations: tuple[BillableOperation, ...]
    cost: CostCalculation
    pricing_manifest_sha256: str
    pricing_effective_at: str | None
    authorized_spend_usd: Decimal | None
    authorized_spend_exceeded: bool | None
    setup_metadata: Mapping[str, Any]
    schema: str = OPERATION_SCHEMA

    @property
    def accounting_status(self) -> str:
        if self.usage_normalization_error is not None or self.cost.unpriced:
            return "failed-accounting"
        return "complete"

    @property
    def error_type(self) -> str | None:
        if self.failure_code is not None:
            return self.failure_code
        if self.usage_normalization_error is not None:
            return "invalid_provider_usage"
        if "provider_token_usage_incomplete" in self.cost.unpriced_reasons:
            return "missing_provider_usage"
        if self.cost.unpriced:
            return "unpriced_operation"
        return None

    def to_record(self) -> dict[str, Any]:
        cost_record = self.cost.to_record()
        return {
            "schema": self.schema,
            "operation_id": self.operation_id,
            "case_id": self.case_id,
            "seed": self.seed,
            "profile_id": self.profile_id,
            "input_sha256": self.input_sha256,
            "requested_model": self.requested_model,
            "returned_model": self.returned_model,
            "model": self.returned_model or self.requested_model,
            "settings": _json_safe(self.settings),
            "timeout_seconds": self.timeout_seconds,
            "application_retries": self.application_retries,
            "sdk_retries": self.sdk_retries,
            "planned_attempts": 1,
            "attempt_number": 1,
            "executor_call_count": self.executor_call_count,
            "provider_request_id": self.provider_request_id,
            "response_id": self.response_id,
            "provider_status": self.provider_status,
            "status": self.accounting_status,
            "outcome": self.outcome,
            "error_type": self.error_type,
            "failure_code": self.failure_code,
            "failure_message": self.failure_message,
            "provider_elapsed_seconds": self.provider_elapsed_seconds,
            "wall_clock_seconds": self.provider_elapsed_seconds,
            "end_to_end_elapsed_seconds": self.end_to_end_elapsed_seconds,
            "provider_latency_start": "immediately_before_executor_call",
            "provider_latency_end": "immediately_after_executor_return_or_raise",
            "end_to_end_latency_end": "after_output_persistence_or_terminal_failure",
            "output_path": self.output_path,
            "output_byte_count": self.output_byte_count,
            "output_sha256": self.output_sha256,
            "usage": self.usage.to_record(),
            "input_tokens": self.usage.input_tokens,
            "cached_input_tokens": self.usage.cached_input_tokens,
            "output_tokens": self.usage.output_tokens,
            "reasoning_tokens": self.usage.reasoning_tokens,
            "total_tokens": self.usage.total_tokens,
            "usage_normalization_error": self.usage_normalization_error,
            "billable_operations": [row.to_record() for row in self.billable_operations],
            **cost_record,
            "pricing_manifest_sha256": self.pricing_manifest_sha256,
            "pricing_effective_at": self.pricing_effective_at,
            "authorized_spend_usd": (
                decimal_to_json(self.authorized_spend_usd)
                if self.authorized_spend_usd is not None
                else None
            ),
            "authorized_spend_exceeded": self.authorized_spend_exceeded,
            "setup_metadata": _json_safe(self.setup_metadata),
            "generated_chronicle_definition": (
                "provider completed, nonempty UTF-8 text persisted, and output bytes hashed"
            ),
        }


def execute_narrative_once(
    executor: Callable[[NarrativeRequest], Any],
    *,
    request: NarrativeRequest,
    pricing_manifest: PricingManifest,
    clock: Callable[[], float] = time.perf_counter,
) -> NarrativeOperationRecord:
    """Invoke ``executor`` once and account for its result, including failures.

    For an externally billable executor the manifest must already contain the
    owner's non-null spend authorization and frozen pricing provenance. Output is created
    exclusively (``xb``), so an earlier chronicle is never overwritten.
    """

    if request.external_api_billable and not pricing_manifest.ready_for_billable_execution:
        raise NarrativeAccountingError(
            "billable narrative execution requires a frozen pricing manifest and owner-authorized spend threshold"
        )
    if (
        request.external_api_billable
        and request.requested_model not in pricing_manifest.models
    ):
        raise NarrativeAccountingError(
            "billable narrative execution requires an exact requested-model price before calling"
        )

    executor_call_count = 0
    returned_model = None
    provider_request_id = None
    response_id = None
    provider_status = None
    raw_usage = None
    operations: tuple[BillableOperation, ...] = ()
    output_bytes: bytes | None = None
    failure_code = None
    failure_message = None

    started = clock()
    provider_finished: float | None = None
    execution_stage = "provider_call"
    try:
        executor_call_count += 1
        response = executor(request)
        provider_finished = clock()
        execution_stage = "response_processing"
        provider_result = normalize_provider_result(response)
        returned_model = provider_result.returned_model
        provider_request_id = provider_result.provider_request_id
        response_id = provider_result.response_id
        provider_status = provider_result.status
        raw_usage = provider_result.usage
        operations = provider_result.billable_operations
        text = provider_result.text
        if provider_status not in _SUCCESS_STATUSES:
            failure_code = "provider_not_completed"
            failure_message = f"provider terminal status was {provider_status!r}"
        elif text is None or not text.strip():
            failure_code = "empty_response"
            failure_message = "provider completed without nonempty narrative text"
        else:
            try:
                output_bytes = text.encode("utf-8")
                request.output_path.parent.mkdir(parents=True, exist_ok=True)
                with request.output_path.open("xb") as output_file:
                    output_file.write(output_bytes)
            except Exception as exc:
                output_bytes = None
                failure_code = "output_persistence_error"
                failure_message = f"{type(exc).__name__}: {exc}"
    except ProviderCallFailure as exc:
        if provider_finished is None:
            provider_finished = clock()
        returned_model = exc.returned_model
        provider_request_id = exc.provider_request_id
        response_id = exc.response_id
        provider_status = exc.provider_status
        raw_usage = exc.usage
        operations = exc.billable_operations
        failure_code = exc.failure_code
        failure_message = str(exc)
    except Exception as exc:
        if provider_finished is None:
            provider_finished = clock()
        failure_code = (
            "provider_exception"
            if execution_stage == "provider_call"
            else "response_processing_error"
        )
        failure_message = f"{type(exc).__name__}: {exc}"

    finished = clock()
    assert provider_finished is not None
    usage_error = None
    try:
        usage = normalize_token_usage(raw_usage)
    except NarrativeAccountingError as exc:
        usage_error = str(exc)
        usage = TokenUsage(None, None, None, None, None, _json_safe(raw_usage))
    cost = calculate_cost(
        usage=usage,
        returned_model=returned_model,
        manifest=pricing_manifest,
        billable_operations=operations,
    )
    if usage_error is not None:
        extra_reasons = cost.unpriced_reasons + ("provider_token_usage_invalid",)
        cost = CostCalculation(
            cost_usd=None,
            known_priced_subtotal_usd=cost.known_priced_subtotal_usd,
            unpriced=True,
            unpriced_reasons=extra_reasons,
            breakdown=cost.breakdown,
        )

    ceiling = pricing_manifest.authorized_spend_usd
    exceeded = (
        cost.cost_usd > ceiling
        if cost.cost_usd is not None and ceiling is not None
        else None
    )
    return NarrativeOperationRecord(
        operation_id=request.operation_id,
        case_id=request.case_id,
        seed=request.seed,
        profile_id=request.profile_id,
        input_sha256=request.input_sha256,
        requested_model=request.requested_model,
        returned_model=returned_model,
        settings=request.settings,
        timeout_seconds=request.timeout_seconds,
        application_retries=request.application_retries,
        sdk_retries=request.sdk_retries,
        executor_call_count=executor_call_count,
        provider_request_id=provider_request_id,
        response_id=response_id,
        provider_status=provider_status,
        outcome="generated" if failure_code is None and output_bytes is not None else "failed",
        failure_code=failure_code,
        failure_message=failure_message,
        provider_elapsed_seconds=provider_finished - started,
        end_to_end_elapsed_seconds=finished - started,
        output_path=str(request.output_path),
        output_byte_count=len(output_bytes) if output_bytes is not None else None,
        output_sha256=sha256_bytes(output_bytes) if output_bytes is not None else None,
        usage=usage,
        usage_normalization_error=usage_error,
        billable_operations=operations,
        cost=cost,
        pricing_manifest_sha256=pricing_manifest.sha256,
        pricing_effective_at=pricing_manifest.effective_at,
        authorized_spend_usd=ceiling,
        authorized_spend_exceeded=exceeded,
        setup_metadata=request.setup_metadata,
    )


@dataclass(frozen=True)
class NarrativeAccountingSummary:
    planned_attempts: int
    attempted_operations: int
    successful_chronicles: int
    failed_operations: int
    complete_accounting_operations: int
    failed_accounting_operations: int
    priced_operations: int
    unpriced_operations: int
    input_tokens_reported: int
    input_tokens_reporting_operations: int
    cached_input_tokens_reported: int
    cached_input_tokens_reporting_operations: int
    output_tokens_reported: int
    output_tokens_reporting_operations: int
    known_priced_cost_usd: Decimal
    total_cost_usd: Decimal | None
    provider_wall_seconds: float
    end_to_end_wall_seconds: float
    records: tuple[NarrativeOperationRecord, ...]
    schema: str = SUMMARY_SCHEMA

    def to_record(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "planned_attempts": self.planned_attempts,
            "attempted_operations": self.attempted_operations,
            "successful_chronicles": self.successful_chronicles,
            "failed_operations": self.failed_operations,
            "complete_accounting_operations": self.complete_accounting_operations,
            "failed_accounting_operations": self.failed_accounting_operations,
            "priced_operations": self.priced_operations,
            "unpriced_operations": self.unpriced_operations,
            "input_tokens_reported": self.input_tokens_reported,
            "input_tokens_reporting_operations": self.input_tokens_reporting_operations,
            "cached_input_tokens_reported": self.cached_input_tokens_reported,
            "cached_input_tokens_reporting_operations": (
                self.cached_input_tokens_reporting_operations
            ),
            "output_tokens_reported": self.output_tokens_reported,
            "output_tokens_reporting_operations": self.output_tokens_reporting_operations,
            "known_priced_cost_usd": decimal_to_json(self.known_priced_cost_usd),
            "total_cost_usd": (
                decimal_to_json(self.total_cost_usd) if self.total_cost_usd is not None else None
            ),
            "total_cost_denominator": (
                "all attempted operations" if self.total_cost_usd is not None else None
            ),
            "provider_wall_seconds": self.provider_wall_seconds,
            "end_to_end_wall_seconds": self.end_to_end_wall_seconds,
            "records": [record.to_record() for record in self.records],
        }


def summarize_narrative_operations(
    records: Iterable[NarrativeOperationRecord],
    *,
    planned_attempts: int,
) -> NarrativeAccountingSummary:
    """Aggregate calls without dropping failures or treating unknown cost as zero."""

    rows = tuple(records)
    if planned_attempts < 0:
        raise NarrativeAccountingError("planned_attempts must be nonnegative")
    if len(rows) > planned_attempts:
        raise NarrativeAccountingError("attempted operations exceeds planned_attempts")

    def token_total(name: str) -> tuple[int, int]:
        values = [getattr(row.usage, name) for row in rows]
        reported = [value for value in values if value is not None]
        return sum(reported), len(reported)

    input_total, input_denominator = token_total("input_tokens")
    cached_total, cached_denominator = token_total("cached_input_tokens")
    output_total, output_denominator = token_total("output_tokens")
    known_cost = sum(
        (row.cost.known_priced_subtotal_usd for row in rows),
        Decimal("0"),
    )
    any_unpriced = any(row.cost.unpriced for row in rows)
    return NarrativeAccountingSummary(
        planned_attempts=planned_attempts,
        attempted_operations=len(rows),
        successful_chronicles=sum(row.outcome == "generated" for row in rows),
        failed_operations=sum(row.outcome == "failed" for row in rows),
        complete_accounting_operations=sum(
            row.accounting_status == "complete" for row in rows
        ),
        failed_accounting_operations=sum(
            row.accounting_status == "failed-accounting" for row in rows
        ),
        priced_operations=sum(not row.cost.unpriced for row in rows),
        unpriced_operations=sum(row.cost.unpriced for row in rows),
        input_tokens_reported=input_total,
        input_tokens_reporting_operations=input_denominator,
        cached_input_tokens_reported=cached_total,
        cached_input_tokens_reporting_operations=cached_denominator,
        output_tokens_reported=output_total,
        output_tokens_reporting_operations=output_denominator,
        known_priced_cost_usd=known_cost,
        total_cost_usd=None if any_unpriced else known_cost,
        provider_wall_seconds=sum(row.provider_elapsed_seconds for row in rows),
        end_to_end_wall_seconds=sum(row.end_to_end_elapsed_seconds for row in rows),
        records=rows,
    )
