"""Plain language:
    Request optional historical prose from the configured model.

Technical role:
    Read provider settings, prepare prompts and extract response text with the caller's
    error policy.
"""

import json
import os

from src.core.environment import load_local_env_file
# Public narrative helpers also available from the original provider module.
from src.narrative.narrative_summary import build_ai_interpretation_summary
from src.narrative.narrator import enrich_summary_with_narrator_origin_context
from src.narrative.prompts import (
    AI_INTERPRETATION_SYSTEM_PROMPT,
    BOUENI_REMNANT_NARRATOR_SYSTEM_PROMPT,
    VICTOR_HISTORY_SYSTEM_PROMPT,
    build_boueni_narrator_prompt,
)
from src.narrative.story_seeds import enrich_summary_for_narrative_rag


load_local_env_file()


AI_INTERPRETATION_MODEL = os.getenv("CLASHVERGENCE_AI_MODEL", "gpt-5.5")
AI_INTERPRETATION_TEMPERATURE = float(
    os.getenv("CLASHVERGENCE_AI_TEMPERATURE", "0.45")
)
AI_INTERPRETATION_MAX_OUTPUT_TOKENS = int(
    os.getenv("CLASHVERGENCE_AI_MAX_OUTPUT_TOKENS", "4200")
)
VICTOR_HISTORY_MAX_OUTPUT_TOKENS = int(
    os.getenv("CLASHVERGENCE_VICTOR_HISTORY_MAX_OUTPUT_TOKENS", "220")
)
AI_INTERPRETATION_ENABLED = os.getenv(
    "CLASHVERGENCE_ENABLE_AI_INTERPRETATION",
    "0",
).lower() in {"1", "true", "yes", "on"}


def is_ai_interpretation_enabled(*, enabled_override: bool | None = None):
    """Returns whether AI interpretation is enabled and configured."""
    enabled = AI_INTERPRETATION_ENABLED if enabled_override is None else enabled_override
    return enabled and bool(os.getenv("OPENAI_API_KEY"))


def _extract_response_text(response):
    """Returns the plain text from an OpenAI responses API result."""
    output_text = getattr(response, "output_text", None)
    if output_text:
        return output_text.strip()

    collected = []
    for output_item in getattr(response, "output", []):
        for content_item in getattr(output_item, "content", []):
            text = getattr(content_item, "text", None)
            if text:
                collected.append(text)

    return "\n".join(collected).strip()


def _generate_ai_paragraph(
    summary: dict,
    system_prompt: str,
    max_output_tokens: int,
    *,
    strict: bool = False,
    enabled_override: bool | None = None,
) -> str | None:
    """Returns one AI-written paragraph for the provided summary and prompt."""
    if not is_ai_interpretation_enabled(enabled_override=enabled_override):
        if strict:
            raise RuntimeError(
                "AI interpretation is not enabled. Set CLASHVERGENCE_ENABLE_AI_INTERPRETATION=1 and provide OPENAI_API_KEY."
            )
        return None

    try:
        from openai import OpenAI
    except ImportError as exc:
        if strict:
            raise RuntimeError("The openai package is not installed.") from exc
        return None

    try:
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        response = client.responses.create(
            model=AI_INTERPRETATION_MODEL,
            temperature=AI_INTERPRETATION_TEMPERATURE,
            max_output_tokens=max_output_tokens,
            input=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": json.dumps(summary, indent=2, sort_keys=True),
                },
            ],
        )
        interpretation = _extract_response_text(response)
        if strict and not interpretation:
            raise RuntimeError("The AI interpretation API returned an empty response.")
        return interpretation or None
    except Exception as exc:
        if strict:
            raise RuntimeError(f"AI interpretation request failed: {exc}") from exc
        return None


def generate_ai_interpretation(
    summary: dict,
    *,
    strict: bool = False,
    enabled_override: bool | None = None,
    rag_context: list[str] | None = None,
    narrator_persona: str | None = None,
) -> str | None:
    """Returns an AI-written interpretation paragraph for one compact summary."""
    system_prompt = AI_INTERPRETATION_SYSTEM_PROMPT
    if rag_context:
        summary = enrich_summary_for_narrative_rag(summary)
        system_prompt = build_boueni_narrator_prompt(
            rag_context,
            narrator_persona=narrator_persona,
        )
    return _generate_ai_paragraph(
        summary=summary,
        system_prompt=system_prompt,
        max_output_tokens=AI_INTERPRETATION_MAX_OUTPUT_TOKENS,
        strict=strict,
        enabled_override=enabled_override,
    )


def generate_victor_history(summary: dict, *, strict: bool = False) -> str | None:
    """Returns an AI-written victor-history paragraph for one compact summary."""
    return _generate_ai_paragraph(
        summary=summary,
        system_prompt=VICTOR_HISTORY_SYSTEM_PROMPT,
        max_output_tokens=VICTOR_HISTORY_MAX_OUTPUT_TOKENS,
        strict=strict,
    )
