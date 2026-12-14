"""Plain language:
    Keep bounded values inside the ranges used by the simulation.

Technical role:
    Clamp a numeric input to inclusive lower and upper limits.
"""

from __future__ import annotations


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))
