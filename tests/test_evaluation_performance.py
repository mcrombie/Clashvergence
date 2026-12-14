"""Plain language:
    Protect the behavior of performance measurement.

Technical role:
    Exercise timing and scaling calculations against reference cases through regression
    cases.
"""

import unittest

from src.evaluation.performance import (
    COMPLETED,
    FAILED,
    LINEAR_OR_BETTER,
    UNCOMPUTABLE,
    WORSE_THAN_LINEAR,
    MemoryCheckpoint,
    PerformanceObservation,
    RSSSampler,
    classify_scaling,
    measure_memory_growth,
    measure_turns,
    retained_growth_slope_bytes_per_turn,
)


class _Clock:
    def __init__(self, *values: float):
        self._values = iter(values)

    def __call__(self) -> float:
        return next(self._values)


def _observation(
    size: int,
    repetition: int,
    seconds_per_turn: float,
    *,
    status: str = COMPLETED,
) -> PerformanceObservation:
    turns = 10 if status == COMPLETED else 4
    return PerformanceObservation(
        workload_id=f"factions-{size}",
        scaling_axis="faction_count",
        scale_value=size,
        repetition=repetition,
        requested_turns=10,
        completed_turns=turns,
        elapsed_wall_nanoseconds=int(seconds_per_turn * turns * 1_000_000_000),
        region_count=96,
        starting_faction_count=size,
        mean_active_factions=float(size),
        peak_active_factions=size,
        status=status,
        failure_code="SyntheticFailure" if status == FAILED else None,
        active_faction_samples=(size,) * turns,
    )


class PerformanceMeasurementTests(unittest.TestCase):
    def test_turns_per_second_publishes_exact_numerator_and_denominator(self):
        calls = 0

        def turn():
            nonlocal calls
            calls += 1

        observation = measure_turns(
            turn,
            workload_id="baseline",
            scaling_axis="baseline",
            scale_value=37,
            repetition=1,
            requested_turns=8,
            region_count=37,
            starting_faction_count=4,
            active_faction_count=lambda: 4,
            warmup_turns=0,
            clock=_Clock(
                *(
                    timestamp
                    for turn_index in range(8)
                    for timestamp in (
                        100_000_000_000 + turn_index * 1_000_000_000,
                        100_250_000_000 + turn_index * 1_000_000_000,
                    )
                )
            ),
        )

        self.assertEqual(calls, 8)
        self.assertEqual(observation.turns_per_second, 4.0)
        self.assertEqual(observation.seconds_per_turn, 0.25)
        record = observation.to_record()
        self.assertEqual(record["turns_per_second_numerator"], 8)
        self.assertEqual(record["turns_per_second_denominator_seconds"], 2.0)
        self.assertIsNone(record["runtime_acceptance_ceiling"])

    def test_active_faction_observation_is_outside_each_timed_turn_interval(self):
        events = []
        timestamps = iter((10, 40, 100, 150))

        def clock():
            events.append("clock")
            return next(timestamps)

        def turn():
            events.append("turn")

        def active_factions():
            events.append("active_factions")
            return 3

        observation = measure_turns(
            turn,
            workload_id="timing-boundary",
            scaling_axis="baseline",
            scale_value=37,
            repetition=1,
            requested_turns=2,
            region_count=37,
            starting_faction_count=3,
            active_faction_count=active_factions,
            warmup_turns=0,
            clock=clock,
        )

        self.assertEqual(
            events,
            [
                "clock",
                "turn",
                "clock",
                "active_factions",
                "clock",
                "turn",
                "clock",
                "active_factions",
            ],
        )
        self.assertEqual(observation.elapsed_wall_nanoseconds, 80)
        self.assertEqual(observation.active_faction_samples, (3, 3))
        self.assertIn(
            "active_faction_count_observation",
            observation.to_record()["timing_boundary"]["excludes"],
        )

    def test_failed_repetition_is_returned_and_not_retried(self):
        calls = 0

        def turn():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError("turn exploded")

        observation = measure_turns(
            turn,
            workload_id="failure",
            scaling_axis="baseline",
            scale_value=37,
            repetition=1,
            requested_turns=10,
            region_count=37,
            starting_faction_count=4,
            warmup_turns=0,
            clock=_Clock(
                1_000_000_000,
                2_000_000_000,
                2_000_000_000,
                3_000_000_000,
                3_000_000_000,
            ),
        )

        self.assertEqual(calls, 3)
        self.assertEqual(observation.status, FAILED)
        self.assertEqual(observation.completed_turns, 2)
        self.assertEqual(observation.failure_code, "RuntimeError")
        self.assertEqual(observation.turns_per_second, 1.0)

    def test_warmup_failure_is_published_without_a_timing_denominator(self):
        calls = 0

        def turn():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError("warmup exploded")

        observation = measure_turns(
            turn,
            workload_id="warmup-failure",
            scaling_axis="baseline",
            scale_value=37,
            repetition=1,
            requested_turns=8,
            region_count=37,
            starting_faction_count=4,
            warmup_turns=5,
        )

        self.assertEqual(calls, 3)
        self.assertEqual(observation.status, FAILED)
        self.assertEqual(observation.completed_warmup_turns, 2)
        self.assertEqual(observation.completed_turns, 0)
        self.assertEqual(observation.elapsed_wall_nanoseconds, 0)
        self.assertIsNone(observation.turns_per_second)

    def test_scaling_at_exact_boundary_is_linear_or_better(self):
        rows = []
        for repetition in range(1, 4):
            rows.extend(
                [
                    _observation(2, repetition, 1.0),
                    _observation(4, repetition, 2.0),
                    _observation(8, repetition, 4.0),
                ]
            )

        summary = classify_scaling(
            rows,
            axis="faction_count",
            declared_sizes=[2, 4, 8],
            expected_repetitions_per_cell=3,
        )

        self.assertEqual(summary.classification, LINEAR_OR_BETTER)
        self.assertEqual([ratio.doubling_ratio for ratio in summary.ratios], [2.0, 2.0])

    def test_any_ratio_strictly_over_two_is_worse_than_linear(self):
        rows = [
            _observation(size, repetition, seconds)
            for repetition in range(1, 3)
            for size, seconds in ((2, 1.0), (4, 2.0), (8, 4.001))
        ]

        summary = classify_scaling(
            rows,
            axis="faction_count",
            declared_sizes=[2, 4, 8],
            expected_repetitions_per_cell=2,
        )

        self.assertEqual(summary.classification, WORSE_THAN_LINEAR)
        self.assertGreater(summary.ratios[-1].doubling_ratio, 2.0)

    def test_failed_required_cell_makes_scaling_uncomputable(self):
        rows = [
            _observation(2, 1, 1.0),
            _observation(4, 1, 2.0, status=FAILED),
        ]
        summary = classify_scaling(
            rows,
            axis="faction_count",
            declared_sizes=[2, 4],
            expected_repetitions_per_cell=1,
        )

        self.assertEqual(summary.classification, UNCOMPUTABLE)
        self.assertTrue(summary.uncomputable_reasons)

    def test_memory_growth_records_post_collection_series_and_theil_sen_slope(self):
        rss_values = iter([100, 90, 110, 120, 105, 130, 150, 125])
        sampler = RSSSampler("synthetic-rss", lambda: next(rss_values))
        current_turn = 0
        collection_calls = 0

        def turn():
            nonlocal current_turn
            current_turn += 1

        def collect():
            nonlocal collection_calls
            collection_calls += 1

        observation = measure_memory_growth(
            turn,
            workload_id="memory-baseline",
            requested_turns=4,
            checkpoint_interval_turns=2,
            growth_warmup_turns=0,
            count_snapshot=lambda: {"events": current_turn * 3, "factions": 4},
            rss_sampler=sampler,
            collect=collect,
        )

        self.assertEqual(observation.status, COMPLETED)
        self.assertEqual(observation.completed_turns, 4)
        self.assertEqual(collection_calls, 4)
        self.assertEqual(observation.baseline_rss_bytes, 90)
        self.assertEqual(
            [(sample.turn, sample.phase) for sample in observation.rss_samples[:2]],
            [
                (0, "post_first_stabilization_gc_diagnostic"),
                (0, "post_stabilization_gc_baseline"),
            ],
        )
        self.assertEqual(observation.observed_peak_rss_bytes, 150)
        self.assertEqual(
            observation.observed_peak_rss_bytes,
            max(sample.rss_bytes for sample in observation.rss_samples),
        )
        self.assertEqual(observation.peak_minus_baseline_bytes, 60)
        self.assertEqual(observation.ending_minus_baseline_bytes, 35)
        self.assertEqual([row.turn for row in observation.checkpoints], [0, 2, 4])
        self.assertEqual(
            observation.retained_growth_slope_bytes_per_turn,
            8.75,
        )
        self.assertEqual(observation.checkpoints[-1].counts["events"], 12)
        record = observation.to_record()
        self.assertEqual(
            record["baseline_definition"],
            {
                "metric": "baseline_rss_bytes",
                "turn": 0,
                "gc_collections_before_sample": 2,
                "sample_phase": "post_stabilization_gc_baseline",
                "sample_timing": (
                    "immediately after the second turn-zero garbage collection and "
                    "before the first normal turn"
                ),
                "intermediate_sample_phase": (
                    "post_first_stabilization_gc_diagnostic"
                ),
                "intermediate_sample_role": "included-in-observed-peak-only",
            },
        )
        self.assertIsNone(record["memory_acceptance_ceiling"])

    def test_growth_slope_is_post_warmup_theil_sen_bytes_per_turn(self):
        checkpoints = [
            MemoryCheckpoint(0, 100, 100, 0, 0),
            MemoryCheckpoint(20, 100_000, 100_000, 0, 0),
            MemoryCheckpoint(30, 200, 200, 0, 0),
            MemoryCheckpoint(40, 300, 300, 0, 0),
            MemoryCheckpoint(50, 1_200, 1_200, 0, 0),
        ]
        self.assertEqual(
            retained_growth_slope_bytes_per_turn(checkpoints, warmup_turns=25),
            50.0,
        )


if __name__ == "__main__":
    unittest.main()
