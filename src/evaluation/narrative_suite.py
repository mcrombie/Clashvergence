"""Plain language:
    Measure narrative requests under the evaluation contract.

Technical role:
    Run the one-attempt profile and record outcomes through the accounting layer.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
import json

from src.evaluation.artifacts import sha256_bytes, write_canonical_json
from src.evaluation.narrative_accounting import (
    NarrativeAccountingError,
    NarrativeOperationRecord,
    execute_narrative_once,
    load_pricing_manifest,
    summarize_narrative_operations,
)
from src.evaluation.openai_provider import (
    OpenAIResponsesExecutor,
    build_interpretive_narrative_request,
)


NARRATIVE_SUITE_SCHEMA = "clashvergence.narrative_accounting_suite/1"


def run_narrative_accounting_suite(
    *,
    cases: Sequence[Mapping[str, Any]],
    settings: Mapping[str, Any],
    pricing_manifest_path: Path | str,
    output_dir: Path | str,
    executor: Callable[[Any], Any] | None = None,
    pre_external_side_effect: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Account for the declared chronicles, or publish a pre-call block.

    Each case mapping requires `case_id`, `seed`, and `input_path`. Merely
    running this function cannot spend money while `live_enabled` is false or
    the pricing manifest remains the checked-in owner-input template.
    """

    rows = [dict(case) for case in cases]
    if not rows:
        raise ValueError("at least one narrative case is required")
    live_execution = settings.get("live_enabled") is True
    if live_execution and pre_external_side_effect is None:
        raise NarrativeAccountingError(
            "live provider execution requires a provenance recheck callback"
        )
    if live_execution and pre_external_side_effect is not None:
        # This first check intentionally precedes even pricing-file loading. A
        # second check immediately adjacent to every provider attempt closes
        # drift which occurs while the suite prepares a request.
        pre_external_side_effect()

    destination = Path(output_dir).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"narrative output directory is not empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    pricing = load_pricing_manifest(pricing_manifest_path)
    pricing_bytes = Path(pricing_manifest_path).read_bytes()
    (destination / "pricing-manifest.json").write_bytes(pricing_bytes)

    model = str(settings.get("model") or "")
    planned_attempts = len(rows) * int(settings.get("calls_per_case", 0))
    block_reasons: list[str] = []
    if int(settings.get("calls_per_case", 0)) != 1:
        block_reasons.append("calls_per_case_must_equal_one")
    if settings.get("application_retries") != 0 or settings.get("sdk_retries") != 0:
        block_reasons.append("retry_policy_must_be_zero")
    if settings.get("live_enabled") is not True:
        block_reasons.append("live_execution_disabled_by_contract")
    if not pricing.ready_for_billable_execution:
        block_reasons.append("pricing_or_owner_spend_authorization_not_frozen")
    if not model:
        block_reasons.append("model_not_declared")
    elif model not in pricing.models:
        block_reasons.append("requested_model_has_no_frozen_price")

    suite_spec = {
        "schema": NARRATIVE_SUITE_SCHEMA,
        "cases": [
            {
                "case_id": str(row.get("case_id") or ""),
                "seed": str(row.get("seed") or ""),
                "input_path": str(Path(row["input_path"]).resolve()),
            }
            for row in rows
        ],
        "settings": dict(settings),
        "pricing_manifest_sha256": pricing.sha256,
        "planned_attempts": planned_attempts,
    }
    write_canonical_json(destination / "suite-spec.json", suite_spec)
    if block_reasons:
        blocked = {
            "schema": NARRATIVE_SUITE_SCHEMA,
            "status": "blocked",
            "block_stage": "before-provider-call",
            "block_reasons": block_reasons,
            "planned_attempts": planned_attempts,
            "attempted_operations": 0,
            "executor_call_count": 0,
            "pricing_manifest_sha256": pricing.sha256,
            "authorized_spend_usd": (
                str(pricing.authorized_spend_usd)
                if pricing.authorized_spend_usd is not None
                else None
            ),
            "known_spend_accrued_usd": "0",
            "stopped_for_authorized_spend_threshold": False,
            "stopped_for_unpriced_accounting": False,
            "spend_authorization_semantics": dict(
                settings["spend_authorization_semantics"]
            ),
            "records": [],
        }
        write_canonical_json(destination / "summary.json", blocked)
        return blocked

    actual_executor = executor or OpenAIResponsesExecutor()
    records: list[NarrativeOperationRecord] = []
    accrued_known_cost = Decimal("0")
    ceiling = pricing.authorized_spend_usd
    stopped_for_ceiling = False
    stopped_for_unpriced_accounting = False
    for index, row in enumerate(rows, start=1):
        if ceiling is not None and accrued_known_cost >= ceiling:
            stopped_for_ceiling = True
            break
        case_id = str(row.get("case_id") or "")
        seed = str(row.get("seed") or "")
        if not case_id or not seed:
            raise ValueError("every narrative case requires case_id and seed")
        source_path = Path(row["input_path"]).resolve()
        source_bytes = source_path.read_bytes()
        summary = json.loads(source_bytes.decode("utf-8"))
        if not isinstance(summary, dict):
            raise ValueError(f"narrative input must be a JSON object: {source_path}")
        case_dir = destination / f"case-{index:03d}"
        case_dir.mkdir()
        (case_dir / "source-input.json").write_bytes(source_bytes)
        request = build_interpretive_narrative_request(
            summary,
            operation_id=f"{case_id}:{seed}:interpretive-narrative",
            case_id=case_id,
            seed=seed,
            profile_id="direct",
            model=model,
            output_path=case_dir / "interpretive_narrative.txt",
            timeout_seconds=int(settings["timeout_seconds"]),
            temperature=float(settings["temperature"]),
            max_output_tokens=int(settings["max_output_tokens"]),
            store=bool(settings["store"]),
            setup_metadata={
                "case_id": case_id,
                "seed": seed,
                "source_input_path": str(source_path),
                "source_input_sha256": sha256_bytes(source_bytes),
            },
        )
        if pre_external_side_effect is not None:
            pre_external_side_effect()
        record = execute_narrative_once(
            actual_executor,
            request=request,
            pricing_manifest=pricing,
        )
        accrued_known_cost += record.cost.known_priced_subtotal_usd
        if record.cost.cost_usd is None:
            stopped_for_unpriced_accounting = True
        else:
            cumulative_exceeded = (
                ceiling is not None and accrued_known_cost > ceiling
            )
            record = replace(
                record,
                authorized_spend_exceeded=cumulative_exceeded,
            )
        records.append(record)
        write_canonical_json(case_dir / "operation.json", record.to_record())
        if stopped_for_unpriced_accounting:
            break
        if record.authorized_spend_exceeded or (
            ceiling is not None and accrued_known_cost >= ceiling
        ):
            stopped_for_ceiling = True
            break

    aggregate = summarize_narrative_operations(records, planned_attempts=planned_attempts)
    summary = aggregate.to_record()
    summary.update(
        {
            "suite_schema": NARRATIVE_SUITE_SCHEMA,
            "status": (
                "complete"
                if len(records) == planned_attempts
                and aggregate.failed_operations == 0
                and aggregate.failed_accounting_operations == 0
                and not stopped_for_ceiling
                and not stopped_for_unpriced_accounting
                else "fail"
            ),
            "stopped_for_authorized_spend_threshold": stopped_for_ceiling,
            "stopped_for_unpriced_accounting": stopped_for_unpriced_accounting,
            "known_spend_accrued_usd": str(accrued_known_cost),
            "spend_authorization_semantics": dict(
                settings["spend_authorization_semantics"]
            ),
            "pricing_manifest_sha256": pricing.sha256,
            "authorized_spend_usd": str(ceiling) if ceiling is not None else None,
        }
    )
    write_canonical_json(destination / "summary.json", summary)
    return summary
