"""Plain language:
    Make evaluation outputs traceable to their inputs.

Technical role:
    Calculate canonical hashes, capture repository identity and describe artifacts in
    manifests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Mapping
import json
import os
import platform
import re
import subprocess
import sys
import time
from uuid import uuid4


RUN_MANIFEST_SCHEMA = "clashvergence.run_manifest/1"
_SAFE_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")
_WINDOWS_RESERVED_COMPONENTS = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
BEHAVIOR_ENVIRONMENT_KEYS = (
    "CLASHVERGENCE_AI_MODEL",
    "CLASHVERGENCE_AI_TEMPERATURE",
    "CLASHVERGENCE_AI_MAX_OUTPUT_TOKENS",
    "CLASHVERGENCE_ENABLE_AI_INTERPRETATION",
    "CLASHVERGENCE_ENABLE_AI_FACTION_NAMING",
    "PYTHONHASHSEED",
)


def canonical_json_bytes(value: Any) -> bytes:
    """Encode the harness JSON contract: UTF-8, LF, sorted keys, finite numbers."""

    text = json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return (text + "\n").encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def canonical_json_sha256(value: Any) -> str:
    """Hash a config or observation using the harness's declared JSON bytes."""

    return sha256_bytes(canonical_json_bytes(value))


def sha256_file(path: Path | str) -> str:
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_canonical_json(path: Path | str, value: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(canonical_json_bytes(value))


def _git(repository: Path, *args: str, check: bool = True) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repository,
        check=check,
        capture_output=True,
    )
    return completed.stdout


def _dirty_fingerprint(repository: Path, status_lines: list[str]) -> str:
    digest = sha256()
    digest.update(_git(repository, "diff", "--binary", "HEAD"))
    for line in status_lines:
        digest.update(line.encode("utf-8", errors="surrogateescape"))
        digest.update(b"\0")
        status = line[:2]
        path_text = line[3:]
        if " -> " in path_text:
            path_text = path_text.split(" -> ", 1)[1]
        if status == "??":
            candidate = repository / path_text
            if candidate.is_file():
                digest.update(candidate.read_bytes())
            elif candidate.is_dir():
                for nested in sorted(path for path in candidate.rglob("*") if path.is_file()):
                    digest.update(nested.relative_to(repository).as_posix().encode("utf-8"))
                    digest.update(b"\0")
                    digest.update(nested.read_bytes())
    return digest.hexdigest()


def collect_repository_identity(repository: Path | str) -> dict[str, Any]:
    root = Path(repository).resolve()
    commit = _git(root, "rev-parse", "HEAD").decode("ascii").strip()
    raw_status = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
    status_lines = raw_status.decode("utf-8", errors="surrogateescape").splitlines()
    clean = not status_lines
    return {
        "commit": commit,
        "working_tree": "clean" if clean else "dirty",
        "dirty_fingerprint": None if clean else _dirty_fingerprint(root, status_lines),
        "status_entries": len(status_lines),
    }


def commit_is_ancestor(
    repository: Path | str,
    *,
    ancestor: str,
    descendant: str,
) -> bool:
    """Return whether two committed identities satisfy the frozen lineage rule."""

    completed = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=Path(repository).resolve(),
        check=False,
        capture_output=True,
    )
    if completed.returncode == 0:
        return True
    if completed.returncode == 1:
        return False
    detail = completed.stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(f"unable to verify evaluation implementation lineage: {detail}")


def collect_committed_file_identity(
    repository: Path | str,
    path: Path | str,
    *,
    commit: str,
) -> dict[str, Any]:
    """Describe whether ``path`` is exactly the blob committed at ``commit``.

    A hash alone proves which bytes were read, but not that those bytes were
    part of the producing revision.  Runs of record use this check for their
    contract and live narrative pricing manifest.
    """

    root = Path(repository).resolve()
    resolved = Path(path).resolve()
    working_bytes = resolved.read_bytes()
    try:
        relative_path = resolved.relative_to(root).as_posix()
    except ValueError:
        return {
            "path": str(resolved),
            "repository_relative_path": None,
            "commit": commit,
            "inside_repository": False,
            "tracked_at_commit": False,
            "byte_identical_to_commit": False,
            "working_sha256": sha256_bytes(working_bytes),
            "committed_sha256": None,
        }

    completed = subprocess.run(
        ["git", "show", f"{commit}:{relative_path}"],
        cwd=root,
        check=False,
        capture_output=True,
    )
    tracked = completed.returncode == 0
    committed_bytes = completed.stdout if tracked else None
    return {
        "path": str(resolved),
        "repository_relative_path": relative_path,
        "commit": commit,
        "inside_repository": True,
        "tracked_at_commit": tracked,
        "byte_identical_to_commit": tracked and committed_bytes == working_bytes,
        "working_sha256": sha256_bytes(working_bytes),
        "committed_sha256": (
            sha256_bytes(committed_bytes) if committed_bytes is not None else None
        ),
    }


def collect_environment() -> dict[str, Any]:
    clock = time.get_clock_info("perf_counter")
    behavior_environment = {
        key: os.environ.get(key)
        for key in BEHAVIOR_ENVIRONMENT_KEYS
    }
    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_build": list(platform.python_build()),
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "perf_counter": {
            "implementation": clock.implementation,
            "resolution_seconds": clock.resolution,
            "monotonic": clock.monotonic,
            "adjustable": clock.adjustable,
        },
        "behavior_environment": behavior_environment,
        "openai_api_key_present": bool(os.environ.get("OPENAI_API_KEY")),
    }


def utc_run_id(label: str = "evaluation") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(character if character.isalnum() or character in "-_" else "-" for character in label)
    return f"{stamp}-{safe_label}"


def validate_run_id(run_id: str) -> None:
    """Require the portable, single-component identifier used by run directories."""

    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id must be a non-empty safe path component")
    if run_id in {".", ".."} or "/" in run_id or "\\" in run_id:
        raise ValueError("run_id must be a single safe path component")
    if Path(run_id).is_absolute() or _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise ValueError(
            "run_id must start with an ASCII letter or digit and contain only "
            "ASCII letters, digits, hyphens, and underscores (maximum 128 characters)"
        )
    if run_id.upper() in _WINDOWS_RESERVED_COMPONENTS:
        raise ValueError("run_id must not be a reserved filesystem component")


def create_append_only_run_directory(output_root: Path | str, run_id: str) -> Path:
    """Create a new run directory, failing if the name has ever been used."""

    validate_run_id(run_id)

    resolved_root = Path(output_root).resolve()
    destination = (resolved_root / run_id).resolve()
    if destination.parent != resolved_root:
        raise ValueError("run_id must resolve to a direct child of output_root")
    destination.mkdir(parents=True, exist_ok=False)
    return destination


def first_byte_difference(left: bytes, right: bytes) -> int | None:
    """Return the zero-based first differing offset, including EOF differences."""

    for offset, (left_byte, right_byte) in enumerate(zip(left, right)):
        if left_byte != right_byte:
            return offset
    if len(left) != len(right):
        return min(len(left), len(right))
    return None


@dataclass
class ArtifactRecord:
    relative_path: str
    bytes: int
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.relative_path,
            "bytes": self.bytes,
            "sha256": self.sha256,
        }


@dataclass
class RunArtifacts:
    root: Path
    records: dict[str, ArtifactRecord] = field(default_factory=dict)

    def write_bytes(self, relative_path: str, value: bytes) -> Path:
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise FileExistsError(f"append-only artifact already exists: {path}")
        staging = path.with_name(f".{path.name}.{uuid4().hex}.partial")
        with staging.open("xb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(staging, path)
        try:
            staging.unlink()
        except OSError:
            pass
        self.records[relative_path] = ArtifactRecord(
            relative_path=relative_path,
            bytes=len(value),
            sha256=sha256_bytes(value),
        )
        return path

    def write_json(self, relative_path: str, value: Any) -> Path:
        return self.write_bytes(relative_path, canonical_json_bytes(value))

    def write_text(self, relative_path: str, value: str) -> Path:
        normalized = value.replace("\r\n", "\n").replace("\r", "\n")
        return self.write_bytes(relative_path, normalized.encode("utf-8"))

    def register_existing(self, path: Path | str) -> ArtifactRecord:
        candidate = Path(path).resolve()
        relative = candidate.relative_to(self.root.resolve()).as_posix()
        record = ArtifactRecord(
            relative_path=relative,
            bytes=candidate.stat().st_size,
            sha256=sha256_file(candidate),
        )
        self.records[relative] = record
        return record

    def build_manifest(
        self,
        *,
        run_id: str,
        contract_sha256: str,
        repository_identity: Mapping[str, Any],
        status: str,
        failures: Iterable[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        return {
            "schema": RUN_MANIFEST_SCHEMA,
            "run_id": run_id,
            "contract_sha256": contract_sha256,
            "repository": dict(repository_identity),
            "status": status,
            "artifacts": [
                self.records[name].to_dict()
                for name in sorted(self.records)
                if name != "artifact-manifest.json"
            ],
            "failures": [dict(failure) for failure in failures],
        }

    def seal_manifest(self, manifest: Mapping[str, Any]) -> Path:
        # The manifest deliberately does not attempt to hash itself.
        return self.write_json("artifact-manifest.json", dict(manifest))
