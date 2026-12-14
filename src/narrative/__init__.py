"""Plain language:
    Keep scripts that import src.narrative working after the package move.

Technical role:
    Expose chronicle functions from reporting while the submodules handle optional
    prose.
"""

from src.reporting.chronicle import (
    DRIVER_ORDER,
    EVENT_PRIORITY,
    EVENT_TYPE_BASE_WEIGHTS,
    MAJOR_EVENT_TYPES,
    NarrativeDriver,
    PHASE_LABELS,
    PhaseAnalysis,
    TURNING_POINT_TYPE_LIMITS,
    _build_driver_breakdown,
    _build_faction_epilogue,
    _build_faction_snapshot_series,
    _build_final_standings,
    _classify_outcome,
    _count_noun,
    _current_region_counts,
    _describe_phase_driver,
    _display_name,
    _event_involves_faction,
    _event_primary_score,
    _event_type_counts,
    _format_turn,
    _get_phase_end_metrics,
    _get_phase_start_metrics,
    _initial_region_counts,
    _peak_metric_value,
    _phase_driver_label,
    _phase_event_bucket,
    _score_turning_point,
    _select_epilogue_factions,
    _summarize_turning_point_event,
    _top_turning_points,
    build_chronicle,
    get_phase_ranges,
    summarize_faction_epilogues,
    summarize_final_standings,
    summarize_phases,
    summarize_place_name_strata,
    summarize_strategic_interpretation,
    summarize_structural_drivers,
    summarize_turning_points,
    summarize_victor_history,
)
