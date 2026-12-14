"""Plain language:
    Decide when to generate prose and how to present it.

Technical role:
    Combine CLI overrides, environment defaults and optional corpus retrieval, and
    format the saved text.
"""

from pathlib import Path

from src.narrative.interpretation import AI_INTERPRETATION_MODEL, is_ai_interpretation_enabled
from src.narrative.style_retrieval import DEFAULT_CORPUS_DIR, build_style_context_for_summary


def should_generate_ai_narrative(args) -> bool:
    if args.ai_narrative == "on":
        return True
    if args.ai_narrative == "off":
        return False
    return is_ai_interpretation_enabled()


def build_ai_narrative_rag_context(args, ai_summary):
    if not getattr(args, "ai_narrative_rag", False):
        return None
    corpus_dir = Path(getattr(args, "ai_narrative_corpus_dir", DEFAULT_CORPUS_DIR))
    print(f"Building AI narrative RAG context from {corpus_dir} ...")
    return build_style_context_for_summary(
        ai_summary,
        corpus_dir=corpus_dir,
        force_rebuild=getattr(args, "ai_narrative_rag_rebuild_index", False),
    )


def format_interpretive_narrative(narrative, rag_context) -> str:
    lines = ["Interpretive Narrative", "", f"Model: {AI_INTERPRETATION_MODEL}"]
    if rag_context:
        lines.extend([
            "",
            f"Narrative RAG: Boueni-descended remnant narrator, {len(rag_context)} style passages",
        ])
    lines.extend(["", narrative])
    return "\n".join(lines).rstrip() + "\n"
