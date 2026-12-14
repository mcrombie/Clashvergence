"""Plain language:
    Measure simulation cost and scaling.

Technical role:
    Collect turn timings and classify changes across workload sizes using the
    contract's metrics.

Objective performance measurements for the Clashvergence evaluation harness.

The helpers in this module deliberately do not define a target throughput or a
memory ceiling.  They record denominators alongside derived values and apply
only the scaling classification frozen by the evaluation contract: an adjacent
doubling ratio greater than 2.0 is worse than linear.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import gc
import os
from pathlib import Path
import statistics
import sys
import time
import tracemalloc
from typing import Any, Callable, Iterable, Mapping


PERFORMANCE_OBSERVATION_SCHEMA_VERSION = "clashvergence.performance-observation.v1"
MEMORY_OBSERVATION_SCHEMA_VERSION = "clashvergence.memory-observation.v1"
SCALING_SUMMARY_SCHEMA_VERSION = "clashvergence.scaling-summary.v1"

MEMORY_BASELINE_GC_COLLECTIONS = 2
MEMORY_BASELINE_SAMPLE_PHASE = "post_stabilization_gc_baseline"
MEMORY_BASELINE_INTERMEDIATE_SAMPLE_PHASE = "post_first_stabilization_gc_diagnostic"

COMPLETED = "completed"
FAILED = "failed"
LINEAR_OR_BETTER = "linear-or-better"
WORSE_THAN_LINEAR = "worse-than-linear"
UNCOMPUTABLE = "uncomputable"


class PerformanceMeasurementError(ValueError):
    """Raised when an observation would have an undefined denominator."""


@dataclass(frozen=True)
class PerformanceObservation:
    """One fresh-process timing repetition.

    ``elapsed_wall_seconds`` is the sum of the individual wall-clock intervals
    immediately around each successful call to the normal turn function.
    Setup, imports, world construction, active-faction observation, artifact
    rendering, disk output, and AI work belong outside this observation.
    """

    workload_id: str
    scaling_axis: str
    scale_value: int
    repetition: int
    requested_turns: int
    completed_turns: int
    elapsed_wall_nanoseconds: int
    region_count: int
    starting_faction_count: int
    mean_active_factions: float | None
    peak_active_factions: int | None
    status: str = COMPLETED
    failure_code: str | None = None
    failure_message: str | None = None
    warmup_turns: int = 25
    completed_warmup_turns: int = 25
    active_faction_samples: tuple[int, ...] = ()
    schema_version: str = PERFORMANCE_OBSERVATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.workload_id:
            raise PerformanceMeasurementError("workload_id must not be empty")
        if self.scaling_axis not in {"baseline", "map_size", "faction_count"}:
            raise PerformanceMeasurementError(f"unknown scaling_axis: {self.scaling_axis!r}")
        if self.scale_value <= 0 or self.repetition <= 0:
            raise PerformanceMeasurementError("scale_value and repetition must be positive")
        if self.requested_turns <= 0:
            raise PerformanceMeasurementError("requested_turns must be positive")
        if not 0 <= self.completed_turns <= self.requested_turns:
            raise PerformanceMeasurementError("completed_turns is outside the declared denominator")
        if isinstance(self.elapsed_wall_nanoseconds, bool) or not isinstance(
            self.elapsed_wall_nanoseconds, int
        ):
            raise PerformanceMeasurementError("elapsed_wall_nanoseconds must be an integer")
        if self.elapsed_wall_nanoseconds < 0:
            raise PerformanceMeasurementError("elapsed_wall_nanoseconds must be nonnegative")
        if self.completed_turns and self.elapsed_wall_nanoseconds == 0:
            raise PerformanceMeasurementError("turns per second is undefined for zero elapsed time")
        if self.region_count <= 0 or self.starting_faction_count <= 0:
            raise PerformanceMeasurementError("region and starting-faction counts must be positive")
        if self.mean_active_factions is not None and self.mean_active_factions < 0:
            raise PerformanceMeasurementError("mean_active_factions must be nonnegative")
        if self.peak_active_factions is not None and self.peak_active_factions < 0:
            raise PerformanceMeasurementError("peak_active_factions must be nonnegative")
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in self.active_faction_samples
        ):
            raise PerformanceMeasurementError(
                "active_faction_samples must contain nonnegative integers"
            )
        if len(self.active_faction_samples) > self.completed_turns:
            raise PerformanceMeasurementError(
                "active-faction samples cannot outnumber completed turns"
            )
        if self.active_faction_samples:
            if self.mean_active_factions != statistics.fmean(self.active_faction_samples):
                raise PerformanceMeasurementError(
                    "mean_active_factions does not match its published samples"
                )
            if self.peak_active_factions != max(self.active_faction_samples):
                raise PerformanceMeasurementError(
                    "peak_active_factions does not match its published samples"
                )
        elif self.mean_active_factions is not None or self.peak_active_factions is not None:
            raise PerformanceMeasurementError(
                "active-faction aggregates require published sample denominators"
            )
        if self.status not in {COMPLETED, FAILED}:
            raise PerformanceMeasurementError(f"unknown status: {self.status!r}")
        if self.status == COMPLETED and self.completed_turns != self.requested_turns:
            raise PerformanceMeasurementError("a completed observation must finish every requested turn")
        if self.status == COMPLETED and (self.failure_code or self.failure_message):
            raise PerformanceMeasurementError("a completed observation cannot contain a failure")
        if self.status == FAILED and not self.failure_code:
            raise PerformanceMeasurementError("a failed observation must publish a failure_code")
        if self.warmup_turns < 0 or not 0 <= self.completed_warmup_turns <= self.warmup_turns:
            raise PerformanceMeasurementError("completed_warmup_turns is outside its denominator")
        if self.completed_turns and self.completed_warmup_turns != self.warmup_turns:
            raise PerformanceMeasurementError("measured turns cannot precede a complete warmup")

    @property
    def elapsed_wall_seconds(self) -> float:
        return self.elapsed_wall_nanoseconds / 1_000_000_000

    @property
    def turns_per_second(self) -> float | None:
        if self.completed_turns == 0 or self.elapsed_wall_nanoseconds == 0:
            return None
        return self.completed_turns / self.elapsed_wall_seconds

    @property
    def seconds_per_turn(self) -> float | None:
        if self.completed_turns == 0:
            return None
        return self.elapsed_wall_seconds / self.completed_turns

    def to_record(self) -> dict[str, Any]:
        """Return the JSON-ready record, including every metric denominator."""

        return {
            "schema_version": self.schema_version,
            "workload_id": self.workload_id,
            "scaling_axis": self.scaling_axis,
            "scale_value": self.scale_value,
            "repetition": self.repetition,
            "status": self.status,
            "failure_code": self.failure_code,
            "failure_message": self.failure_message,
            "requested_turns": self.requested_turns,
            "completed_turns": self.completed_turns,
            "warmup_turns": self.warmup_turns,
            "completed_warmup_turns": self.completed_warmup_turns,
            "elapsed_wall_nanoseconds": self.elapsed_wall_nanoseconds,
            "elapsed_wall_seconds": self.elapsed_wall_seconds,
            "turns_per_second": self.turns_per_second,
            "turns_per_second_numerator": self.completed_turns,
            "turns_per_second_denominator_seconds": self.elapsed_wall_seconds,
            "seconds_per_turn": self.seconds_per_turn,
            "seconds_per_turn_numerator_seconds": self.elapsed_wall_seconds,
            "seconds_per_turn_denominator": self.completed_turns,
            "region_count": self.region_count,
            "starting_faction_count": self.starting_faction_count,
            "mean_active_factions": self.mean_active_factions,
            "peak_active_factions": self.peak_active_factions,
            "active_faction_samples": list(self.active_faction_samples),
            "active_faction_sample_count": len(self.active_faction_samples),
            "timing_boundary": {
                "clock": "time.perf_counter_ns",
                "elapsed_definition": (
                    "sum of per-successful-turn intervals measured immediately around "
                    "the normal turn function"
                ),
                "start": "immediately before each measured normal turn",
                "end": "immediately after that normal turn returns successfully",
                "includes": ["all_normal_turn_phases", "metrics", "retained_region_history"],
                "excludes": [
                    "imports",
                    "world_construction",
                    "active_faction_count_observation",
                    "between_turn_instrumentation",
                    "artifact_rendering",
                    "disk_output",
                    "ai_work",
                ],
            },
            "descriptive_only": True,
            "runtime_acceptance_ceiling": None,
        }


def measure_turns(
    turn_function: Callable[[], Any],
    *,
    workload_id: str,
    scaling_axis: str,
    scale_value: int,
    repetition: int,
    requested_turns: int,
    region_count: int,
    starting_faction_count: int,
    active_faction_count: Callable[[], int] | None = None,
    warmup_turns: int = 25,
    clock: Callable[[], int] = time.perf_counter_ns,
) -> PerformanceObservation:
    """Time normal turns, publishing partial failed repetitions instead of hiding them.

    Each measured turn has its own clock read immediately before
    ``turn_function`` and immediately after it returns successfully.  Elapsed
    time is the sum of those intervals.  Active-faction observation happens
    after the corresponding interval has closed.  The function performs no
    retry.
    """

    if warmup_turns < 0:
        raise PerformanceMeasurementError("warmup_turns must be nonnegative")
    completed_warmup_turns = 0
    completed_turns = 0
    active_samples: list[int] = []
    status = COMPLETED
    failure_code = None
    failure_message = None
    try:
        for _ in range(warmup_turns):
            turn_function()
            completed_warmup_turns += 1
    except Exception as exc:
        status = FAILED
        failure_code = type(exc).__name__
        failure_message = str(exc)

    elapsed_nanoseconds = 0
    if status == COMPLETED:
        try:
            for _ in range(requested_turns):
                started = clock()
                turn_function()
                ended = clock()
                interval_nanoseconds = ended - started
                if interval_nanoseconds < 0:
                    raise PerformanceMeasurementError(
                        "clock moved backwards during a measured turn"
                    )
                elapsed_nanoseconds += interval_nanoseconds
                completed_turns += 1
                if active_faction_count is not None:
                    count = active_faction_count()
                    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                        raise PerformanceMeasurementError(
                            "active_faction_count must return a nonnegative integer"
                        )
                    active_samples.append(count)
        except Exception as exc:  # The failed repetition remains an observation.
            status = FAILED
            failure_code = type(exc).__name__
            failure_message = str(exc)

    mean_active = statistics.fmean(active_samples) if active_samples else None
    peak_active = max(active_samples) if active_samples else None
    return PerformanceObservation(
        workload_id=workload_id,
        scaling_axis=scaling_axis,
        scale_value=scale_value,
        repetition=repetition,
        requested_turns=requested_turns,
        completed_turns=completed_turns,
        elapsed_wall_nanoseconds=elapsed_nanoseconds,
        region_count=region_count,
        starting_faction_count=starting_faction_count,
        mean_active_factions=mean_active,
        peak_active_factions=peak_active,
        status=status,
        failure_code=failure_code,
        failure_message=failure_message,
        warmup_turns=warmup_turns,
        completed_warmup_turns=completed_warmup_turns,
        active_faction_samples=tuple(active_samples),
    )


@dataclass(frozen=True)
class ScalingCell:
    scale_value: int
    expected_repetitions: int
    observed_repetitions: int
    completed_repetitions: int
    median_elapsed_wall_nanoseconds: float | None

    @property
    def median_elapsed_wall_seconds(self) -> float | None:
        if self.median_elapsed_wall_nanoseconds is None:
            return None
        return self.median_elapsed_wall_nanoseconds / 1_000_000_000

    def to_record(self) -> dict[str, Any]:
        return {
            "scale_value": self.scale_value,
            "expected_repetitions": self.expected_repetitions,
            "observed_repetitions": self.observed_repetitions,
            "completed_repetitions": self.completed_repetitions,
            "median_elapsed_wall_nanoseconds": self.median_elapsed_wall_nanoseconds,
            "median_elapsed_wall_seconds": self.median_elapsed_wall_seconds,
            "median_denominator": "completed_repetitions",
        }


@dataclass(frozen=True)
class ScalingRatio:
    smaller_scale_value: int
    larger_scale_value: int
    smaller_median_elapsed_wall_nanoseconds: float
    larger_median_elapsed_wall_nanoseconds: float
    doubling_ratio: float
    classification_boundary: float = 2.0

    @property
    def exceeds_linear_boundary(self) -> bool:
        return self.doubling_ratio > self.classification_boundary

    def to_record(self) -> dict[str, Any]:
        return {
            "smaller_scale_value": self.smaller_scale_value,
            "larger_scale_value": self.larger_scale_value,
            "numerator_median_elapsed_wall_nanoseconds": (
                self.larger_median_elapsed_wall_nanoseconds
            ),
            "denominator_median_elapsed_wall_nanoseconds": (
                self.smaller_median_elapsed_wall_nanoseconds
            ),
            "doubling_ratio": self.doubling_ratio,
            "classification_boundary": self.classification_boundary,
            "boundary_operator_for_worse_than_linear": ">",
            "exceeds_linear_boundary": self.exceeds_linear_boundary,
        }


@dataclass(frozen=True)
class ScalingSummary:
    axis: str
    declared_sizes: tuple[int, ...]
    expected_repetitions_per_cell: int
    cells: tuple[ScalingCell, ...]
    ratios: tuple[ScalingRatio, ...]
    classification: str
    uncomputable_reasons: tuple[str, ...] = ()
    schema_version: str = SCALING_SUMMARY_SCHEMA_VERSION

    def to_record(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "axis": self.axis,
            "declared_sizes": list(self.declared_sizes),
            "expected_repetitions_per_cell": self.expected_repetitions_per_cell,
            "cells": [cell.to_record() for cell in self.cells],
            "ratios": [ratio.to_record() for ratio in self.ratios],
            "classification": self.classification,
            "uncomputable_reasons": list(self.uncomputable_reasons),
            "classification_rule": (
                "linear-or-better iff every adjacent doubling ratio is <= 2.0; "
                "worse-than-linear iff any is > 2.0; uncomputable if a required cell failed"
            ),
            "runtime_acceptance_ceiling": None,
        }


def classify_scaling(
    observations: Iterable[PerformanceObservation],
    *,
    axis: str,
    declared_sizes: Iterable[int],
    expected_repetitions_per_cell: int,
) -> ScalingSummary:
    """Classify an exact declared doubling series without dropping failures."""

    if axis not in {"map_size", "faction_count"}:
        raise PerformanceMeasurementError("axis must be 'map_size' or 'faction_count'")
    sizes = tuple(declared_sizes)
    if len(sizes) < 2 or any(size <= 0 for size in sizes):
        raise PerformanceMeasurementError("declared_sizes must contain at least two positive sizes")
    if any(larger != smaller * 2 for smaller, larger in zip(sizes, sizes[1:])):
        raise PerformanceMeasurementError("declared_sizes must be an ordered adjacent-doubling series")
    if expected_repetitions_per_cell <= 0:
        raise PerformanceMeasurementError("expected_repetitions_per_cell must be positive")

    relevant = [observation for observation in observations if observation.scaling_axis == axis]
    cells: list[ScalingCell] = []
    reasons: list[str] = []
    by_size: dict[int, list[PerformanceObservation]] = {
        size: [observation for observation in relevant if observation.scale_value == size]
        for size in sizes
    }

    for size in sizes:
        rows = by_size[size]
        unique_repetitions = {row.repetition for row in rows}
        completed = [row for row in rows if row.status == COMPLETED]
        if len(rows) != expected_repetitions_per_cell:
            reasons.append(
                f"size {size}: expected {expected_repetitions_per_cell} repetitions, observed {len(rows)}"
            )
        if len(unique_repetitions) != len(rows):
            reasons.append(f"size {size}: duplicate repetition identifiers")
        if len(completed) != expected_repetitions_per_cell:
            reasons.append(
                f"size {size}: expected {expected_repetitions_per_cell} completed repetitions, "
                f"observed {len(completed)}"
            )
        median_value = (
            statistics.median(row.elapsed_wall_nanoseconds for row in completed)
            if completed
            else None
        )
        cells.append(
            ScalingCell(
                scale_value=size,
                expected_repetitions=expected_repetitions_per_cell,
                observed_repetitions=len(rows),
                completed_repetitions=len(completed),
                median_elapsed_wall_nanoseconds=median_value,
            )
        )

    ratios: list[ScalingRatio] = []
    for smaller, larger in zip(cells, cells[1:]):
        if (
            smaller.median_elapsed_wall_nanoseconds is None
            or larger.median_elapsed_wall_nanoseconds is None
        ):
            continue
        if smaller.median_elapsed_wall_nanoseconds == 0:
            reasons.append(f"size {smaller.scale_value}: median elapsed runtime is zero")
            continue
        ratios.append(
            ScalingRatio(
                smaller_scale_value=smaller.scale_value,
                larger_scale_value=larger.scale_value,
                smaller_median_elapsed_wall_nanoseconds=(
                    smaller.median_elapsed_wall_nanoseconds
                ),
                larger_median_elapsed_wall_nanoseconds=(
                    larger.median_elapsed_wall_nanoseconds
                ),
                doubling_ratio=(
                    larger.median_elapsed_wall_nanoseconds
                    / smaller.median_elapsed_wall_nanoseconds
                ),
            )
        )

    if reasons or len(ratios) != len(sizes) - 1:
        classification = UNCOMPUTABLE
    elif any(ratio.exceeds_linear_boundary for ratio in ratios):
        classification = WORSE_THAN_LINEAR
    else:
        classification = LINEAR_OR_BETTER

    return ScalingSummary(
        axis=axis,
        declared_sizes=sizes,
        expected_repetitions_per_cell=expected_repetitions_per_cell,
        cells=tuple(cells),
        ratios=tuple(ratios),
        classification=classification,
        uncomputable_reasons=tuple(reasons),
    )


@dataclass(frozen=True)
class RSSSampler:
    backend: str
    sample: Callable[[], int]


def _sample_rss(sampler: RSSSampler) -> int:
    value = sampler.sample()
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PerformanceMeasurementError(
            f"RSS backend {sampler.backend!r} returned a non-byte value: {value!r}"
        )
    return value


def _windows_rss_sampler() -> RSSSampler:
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCounters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    process = kernel32.GetCurrentProcess()

    def sample() -> int:
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
        return int(counters.WorkingSetSize)

    return RSSSampler("win32.GetProcessMemoryInfo.WorkingSetSize", sample)


def _linux_rss_sampler() -> RSSSampler:
    statm = Path("/proc/self/statm")
    if not statm.is_file():
        raise OSError("/proc/self/statm is unavailable")
    page_size = os.sysconf("SC_PAGE_SIZE")

    def sample() -> int:
        fields = statm.read_text(encoding="ascii").split()
        if len(fields) < 2:
            raise OSError("/proc/self/statm did not contain an RSS field")
        return int(fields[1]) * page_size

    return RSSSampler("linux.procfs.statm.resident_pages", sample)


def resolve_rss_sampler() -> RSSSampler:
    """Return a current-RSS sampler and an explicit backend identifier.

    Peak-only APIs are intentionally not used as a proxy for current RSS.
    """

    if sys.platform == "win32":
        return _windows_rss_sampler()
    if sys.platform.startswith("linux"):
        return _linux_rss_sampler()
    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "No current-RSS backend is available; install psutil or run on Windows/Linux"
        ) from exc
    process = psutil.Process()
    return RSSSampler(f"psutil-{psutil.__version__}.Process.memory_info.rss", lambda: process.memory_info().rss)


@dataclass(frozen=True)
class RSSSample:
    turn: int
    phase: str
    rss_bytes: int

    def to_record(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "phase": self.phase,
            "rss_bytes": self.rss_bytes,
        }


@dataclass(frozen=True)
class MemoryCheckpoint:
    turn: int
    rss_before_collection_bytes: int
    rss_after_collection_bytes: int
    traced_current_bytes: int
    traced_peak_bytes: int
    counts: Mapping[str, int] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "rss_before_collection_bytes": self.rss_before_collection_bytes,
            "rss_after_collection_bytes": self.rss_after_collection_bytes,
            "traced_current_bytes": self.traced_current_bytes,
            "traced_peak_bytes": self.traced_peak_bytes,
            "counts": dict(sorted(self.counts.items())),
        }


@dataclass(frozen=True)
class MemoryObservation:
    workload_id: str
    requested_turns: int
    completed_turns: int
    checkpoint_interval_turns: int
    growth_warmup_turns: int
    rss_backend: str
    baseline_rss_bytes: int
    observed_peak_rss_bytes: int
    ending_rss_bytes: int
    tracemalloc_peak_bytes: int
    checkpoints: tuple[MemoryCheckpoint, ...]
    rss_samples: tuple[RSSSample, ...]
    retained_growth_slope_bytes_per_turn: float | None
    status: str
    failure_code: str | None = None
    failure_message: str | None = None
    schema_version: str = MEMORY_OBSERVATION_SCHEMA_VERSION

    @property
    def peak_minus_baseline_bytes(self) -> int:
        return self.observed_peak_rss_bytes - self.baseline_rss_bytes

    @property
    def ending_minus_baseline_bytes(self) -> int:
        return self.ending_rss_bytes - self.baseline_rss_bytes

    def to_record(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "workload_id": self.workload_id,
            "status": self.status,
            "failure_code": self.failure_code,
            "failure_message": self.failure_message,
            "requested_turns": self.requested_turns,
            "completed_turns": self.completed_turns,
            "checkpoint_interval_turns": self.checkpoint_interval_turns,
            "rss_backend": self.rss_backend,
            "baseline_rss_bytes": self.baseline_rss_bytes,
            "baseline_definition": {
                "metric": "baseline_rss_bytes",
                "turn": 0,
                "gc_collections_before_sample": MEMORY_BASELINE_GC_COLLECTIONS,
                "sample_phase": MEMORY_BASELINE_SAMPLE_PHASE,
                "sample_timing": (
                    "immediately after the second turn-zero garbage collection and "
                    "before the first normal turn"
                ),
                "intermediate_sample_phase": (
                    MEMORY_BASELINE_INTERMEDIATE_SAMPLE_PHASE
                ),
                "intermediate_sample_role": "included-in-observed-peak-only",
            },
            "observed_peak_rss_bytes": self.observed_peak_rss_bytes,
            "peak_minus_baseline_bytes": self.peak_minus_baseline_bytes,
            "ending_rss_bytes": self.ending_rss_bytes,
            "ending_minus_baseline_bytes": self.ending_minus_baseline_bytes,
            "tracemalloc_peak_bytes": self.tracemalloc_peak_bytes,
            "growth_warmup_turns": self.growth_warmup_turns,
            "retained_growth_slope_bytes_per_turn": (
                self.retained_growth_slope_bytes_per_turn
            ),
            "growth_slope_x": "completed_turn_number",
            "growth_slope_y": "post_collection_rss_bytes",
            "growth_slope_method": "Theil-Sen median of all pairwise slopes",
            "growth_slope_sample_filter": "checkpoint turn >= growth_warmup_turns",
            "checkpoints": [checkpoint.to_record() for checkpoint in self.checkpoints],
            "rss_samples": [sample.to_record() for sample in self.rss_samples],
            "observed_peak_sampling": "maximum of every row in rss_samples",
            "memory_acceptance_ceiling": None,
            "descriptive_only": True,
        }


def _validated_counts(counts: Mapping[str, int] | None) -> dict[str, int]:
    result = dict(counts or {})
    for name, value in result.items():
        if not isinstance(name, str) or not name:
            raise PerformanceMeasurementError("memory count names must be nonempty strings")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PerformanceMeasurementError(
                f"memory count {name!r} must be a nonnegative integer"
            )
    return result


def retained_growth_slope_bytes_per_turn(
    checkpoints: Iterable[MemoryCheckpoint],
    *,
    warmup_turns: int = 25,
) -> float | None:
    """Return the post-warmup Theil--Sen slope in retained RSS bytes/turn."""

    if warmup_turns < 0:
        raise PerformanceMeasurementError("warmup_turns must be nonnegative")
    rows = sorted(
        (row for row in checkpoints if row.turn >= warmup_turns),
        key=lambda row: row.turn,
    )
    if len(rows) < 2:
        return None
    slopes = [
        (later.rss_after_collection_bytes - earlier.rss_after_collection_bytes)
        / (later.turn - earlier.turn)
        for index, earlier in enumerate(rows)
        for later in rows[index + 1 :]
        if later.turn != earlier.turn
    ]
    if not slopes:
        return None
    return statistics.median(slopes)


def measure_memory_growth(
    turn_function: Callable[[], Any],
    *,
    workload_id: str,
    requested_turns: int,
    checkpoint_interval_turns: int = 10,
    growth_warmup_turns: int = 25,
    count_snapshot: Callable[[], Mapping[str, int]] | None = None,
    rss_sampler: RSSSampler | None = None,
    collect: Callable[[], Any] = gc.collect,
) -> MemoryObservation:
    """Measure RSS and traced allocation growth for a long normal-turn run.

    At turn zero, two garbage collections stabilize the process.  The RSS
    sample after the first is diagnostic and participates only in the observed
    peak; ``baseline_rss_bytes`` is the sample immediately after the second,
    before the first normal turn.  RSS is then sampled after every completed
    turn to define the observed peak.  At every interval and the final
    completed turn, garbage collection is forced before recording the
    retained-RSS series used for the post-warmup Theil--Sen slope.
    Failures are returned as failed observations and are never retried.
    """

    if not workload_id:
        raise PerformanceMeasurementError("workload_id must not be empty")
    if requested_turns <= 0:
        raise PerformanceMeasurementError("requested_turns must be positive")
    if checkpoint_interval_turns <= 0:
        raise PerformanceMeasurementError("checkpoint_interval_turns must be positive")
    if growth_warmup_turns < 0:
        raise PerformanceMeasurementError("growth_warmup_turns must be nonnegative")
    sampler = rss_sampler or resolve_rss_sampler()
    snapshot = count_snapshot or (lambda: {})

    tracing_was_active = tracemalloc.is_tracing()
    if not tracing_was_active:
        tracemalloc.start()
    tracemalloc.reset_peak()

    checkpoints: list[MemoryCheckpoint] = []
    rss_samples: list[RSSSample] = []
    completed_turns = 0
    status = COMPLETED
    failure_code = None
    failure_message = None
    try:
        collect()
        baseline_before = _sample_rss(sampler)
        rss_samples.append(
            RSSSample(
                0,
                MEMORY_BASELINE_INTERMEDIATE_SAMPLE_PHASE,
                baseline_before,
            )
        )
        collect()
        baseline_after = _sample_rss(sampler)
        rss_samples.append(
            RSSSample(0, MEMORY_BASELINE_SAMPLE_PHASE, baseline_after)
        )
        traced_current, traced_peak = tracemalloc.get_traced_memory()
        checkpoints.append(
            MemoryCheckpoint(
                turn=0,
                rss_before_collection_bytes=baseline_before,
                rss_after_collection_bytes=baseline_after,
                traced_current_bytes=traced_current,
                traced_peak_bytes=traced_peak,
                counts=_validated_counts(snapshot()),
            )
        )
        observed_peak = max(baseline_before, baseline_after)

        for turn in range(1, requested_turns + 1):
            turn_function()
            completed_turns = turn
            rss_after_turn = _sample_rss(sampler)
            rss_samples.append(RSSSample(turn, "after_turn", rss_after_turn))
            observed_peak = max(observed_peak, rss_after_turn)
            if turn % checkpoint_interval_turns == 0 or turn == requested_turns:
                before_collection = rss_after_turn
                collect()
                after_collection = _sample_rss(sampler)
                rss_samples.append(RSSSample(turn, "checkpoint_after_collection", after_collection))
                observed_peak = max(observed_peak, after_collection)
                traced_current, traced_peak = tracemalloc.get_traced_memory()
                checkpoints.append(
                    MemoryCheckpoint(
                        turn=turn,
                        rss_before_collection_bytes=before_collection,
                        rss_after_collection_bytes=after_collection,
                        traced_current_bytes=traced_current,
                        traced_peak_bytes=traced_peak,
                        counts=_validated_counts(snapshot()),
                    )
                )
    except Exception as exc:
        status = FAILED
        failure_code = type(exc).__name__
        failure_message = str(exc)
        # Publish a terminal retained-memory point when instrumentation remains usable.
        if checkpoints and checkpoints[-1].turn != completed_turns:
            try:
                before_collection = _sample_rss(sampler)
                rss_samples.append(
                    RSSSample(completed_turns, "failure_before_collection", before_collection)
                )
                collect()
                after_collection = _sample_rss(sampler)
                rss_samples.append(
                    RSSSample(completed_turns, "failure_after_collection", after_collection)
                )
                observed_peak = max(observed_peak, before_collection, after_collection)
                traced_current, traced_peak = tracemalloc.get_traced_memory()
                checkpoints.append(
                    MemoryCheckpoint(
                        turn=completed_turns,
                        rss_before_collection_bytes=before_collection,
                        rss_after_collection_bytes=after_collection,
                        traced_current_bytes=traced_current,
                        traced_peak_bytes=traced_peak,
                        counts=_validated_counts(snapshot()),
                    )
                )
            except Exception:
                pass
    finally:
        traced_peak_final = tracemalloc.get_traced_memory()[1]
        if not tracing_was_active:
            tracemalloc.stop()

    if not checkpoints:
        raise PerformanceMeasurementError(
            "memory instrumentation failed before the baseline RSS denominator was recorded"
        )
    ending_rss = checkpoints[-1].rss_after_collection_bytes
    return MemoryObservation(
        workload_id=workload_id,
        requested_turns=requested_turns,
        completed_turns=completed_turns,
        checkpoint_interval_turns=checkpoint_interval_turns,
        growth_warmup_turns=growth_warmup_turns,
        rss_backend=sampler.backend,
        baseline_rss_bytes=checkpoints[0].rss_after_collection_bytes,
        observed_peak_rss_bytes=observed_peak,
        ending_rss_bytes=ending_rss,
        tracemalloc_peak_bytes=traced_peak_final,
        checkpoints=tuple(checkpoints),
        rss_samples=tuple(rss_samples),
        retained_growth_slope_bytes_per_turn=(
            retained_growth_slope_bytes_per_turn(
                checkpoints,
                warmup_turns=growth_warmup_turns,
            )
        ),
        status=status,
        failure_code=failure_code,
        failure_message=failure_message,
    )
