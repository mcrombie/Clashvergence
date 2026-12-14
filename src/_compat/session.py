"""Plain language:
    Keep scripts that import src.session working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.gameplay.session import advance_one_turn, create_session, create_session_from_world
from src.gameplay.session_types import (
    DEFAULT_RUNS_DIR,
    RunConfig,
    RunSession,
    TurnResult,
    WORLD_STATE_FILENAME,
)
from src.persistence.session_files import (
    _append_jsonl,
    _append_new_events,
    default_run_directory as _default_run_dir,
    _jsonl_line_count,
    _read_json,
    _reset_session_outputs,
    _resolve_snapshot_count,
    _write_json,
    load_session,
    save_world_state,
    write_snapshot,
)
