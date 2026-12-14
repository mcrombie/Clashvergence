"""Plain language:
    Connect authorized evaluation requests to the narrative provider.

Technical role:
    Build Responses API requests and adapt provider results to the evaluation executor
    interface.

OpenAI Responses adapter for the separately authorized narrative profile.

Importing this module performs no network I/O. The SDK is imported and a client
is constructed only when the injected executor is actually called, after the
accounting layer has validated the frozen pricing manifest and spend authorization.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
import json
import os

from src.evaluation.artifacts import canonical_json_sha256
from src.evaluation.narrative_accounting import NarrativeRequest


class OpenAIResponsesExecutor:
    """One-call adapter whose retry and timeout policy comes from the request."""

    def __init__(self, *, api_key: str | None = None) -> None:
        self._api_key = api_key

    def __call__(self, request: NarrativeRequest) -> Any:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("The optional openai package is not installed.") from exc

        api_key = self._api_key or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for a live narrative call.")
        client = OpenAI(
            api_key=api_key,
            timeout=request.timeout_seconds,
            max_retries=request.sdk_retries,
        )
        settings = dict(request.settings)
        return client.responses.create(
            model=request.requested_model,
            input=request.provider_input,
            temperature=float(settings["temperature"]),
            max_output_tokens=int(settings["max_output_tokens"]),
            store=bool(settings["store"]),
        )


def build_interpretive_narrative_request(
    summary: Mapping[str, Any],
    *,
    operation_id: str,
    case_id: str,
    seed: str,
    profile_id: str,
    model: str,
    output_path: Path | str,
    timeout_seconds: int,
    temperature: float,
    max_output_tokens: int,
    store: bool,
    setup_metadata: Mapping[str, Any],
) -> NarrativeRequest:
    """Build the exact direct-profile input used by Clashvergence today."""

    from src.narrative.prompts import AI_INTERPRETATION_SYSTEM_PROMPT

    provider_input = [
        {"role": "system", "content": AI_INTERPRETATION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(dict(summary), indent=2, ensure_ascii=True, sort_keys=True),
        },
    ]
    settings = {
        "temperature": float(temperature),
        "max_output_tokens": int(max_output_tokens),
        "store": bool(store),
    }
    return NarrativeRequest(
        operation_id=operation_id,
        case_id=case_id,
        seed=seed,
        profile_id=profile_id,
        input_sha256=canonical_json_sha256(provider_input),
        requested_model=str(model),
        settings=settings,
        timeout_seconds=float(timeout_seconds),
        provider_input=provider_input,
        output_path=Path(output_path),
        application_retries=0,
        sdk_retries=0,
        external_api_billable=True,
        setup_metadata=dict(setup_metadata),
    )
