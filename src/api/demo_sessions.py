"""Plain language:
    Manage independent, temporary demo simulations.

Technical role:
    Create, advance and expire in-memory sessions and coordinate requests for faction
    histories.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hashlib
import json
import os
import random
import threading
import time
from typing import Any, Callable
from uuid import uuid4

from src.narrative.interpretation import AI_INTERPRETATION_MODEL
from src.api.demo_history import (
    HISTORY_PROMPT_VERSION,
    HistoryRequestError,
    build_faction_history_source,
    generate_faction_history,
    record_annual_facts,
)
from src.geography.maps import MAPS
from src.gameplay.observer_view import build_observer_snapshot
from src.core.simulation import run_turn
from src.core.world import create_world
from src.geography.world_builder_adapter import (
    WorldBuilderMapLimits,
    build_world_builder_map_definition,
)


class DemoSessionError(RuntimeError):
    """Base exception for public-demo session failures."""


class DemoSessionNotFoundError(DemoSessionError):
    """Raised when a demo session does not exist or has expired."""


class DemoCapacityError(DemoSessionError):
    """Raised when bounded public-demo capacity has been exhausted."""


class DemoRequestError(ValueError):
    """Raised when a public-demo request is invalid."""


@dataclass(frozen=True)
class DemoLimits:
    max_payload_bytes: int = 5 * 1024 * 1024
    max_hexes: int = 20_000
    max_regions: int = 96
    max_factions: int = 10
    max_target_turns: int = 500
    max_sessions: int = 64
    session_ttl_seconds: int = 30 * 60
    max_history_generations: int = 3
    max_history_generations_per_hour: int = 60
    max_concurrent_history_generations: int = 2

    def public_dict(self) -> dict[str, int]:
        return {
            "max_payload_bytes": self.max_payload_bytes,
            "max_hexes": self.max_hexes,
            "max_regions": self.max_regions,
            "max_factions": self.max_factions,
            "max_target_turns": self.max_target_turns,
            "session_ttl_seconds": self.session_ttl_seconds,
            "max_history_generations": self.max_history_generations,
            "max_history_generations_per_hour": self.max_history_generations_per_hour,
            "max_concurrent_history_generations": self.max_concurrent_history_generations,
        }


@dataclass
class DemoSession:
    session_id: str
    world: Any
    target_turns: int
    rng_state: object
    created_at: float
    last_accessed_at: float
    annual_facts: list[dict[str, dict[str, Any]]] = field(default_factory=list)
    history_cache: dict[tuple[int, str, str, str, str], tuple[str, str]] = field(
        default_factory=dict
    )
    history_generation_count: int = 0
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)


_SIMULATION_RANDOM_LOCK = threading.RLock()


def _require_int(value: Any, field_name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DemoRequestError(f"{field_name} must be an integer.")
    if value < minimum or value > maximum:
        raise DemoRequestError(
            f"{field_name} must be between {minimum} and {maximum}."
        )
    return value


def _normalize_seed(value: Any) -> str:
    if value is None:
        return f"demo-{uuid4().hex}"
    if not isinstance(value, str):
        raise DemoRequestError("seed must be a string.")
    value = value.strip()
    if not value:
        return f"demo-{uuid4().hex}"
    if len(value) > 80:
        raise DemoRequestError("seed must be at most 80 characters.")
    return value


def _with_session_state(snapshot: dict[str, Any], session: DemoSession) -> dict[str, Any]:
    result = dict(snapshot)
    result["target_turns"] = session.target_turns
    result["complete"] = int(result.get("turn", 0) or 0) >= session.target_turns
    return result


class DemoSessionManager:
    """Own bounded in-memory simulations without writing run artifacts to disk."""

    def __init__(
        self,
        *,
        limits: DemoLimits | None = None,
        clock: Callable[[], float] = time.monotonic,
        history_generator: Callable[..., tuple[str, str]] = generate_faction_history,
    ) -> None:
        self.limits = limits or DemoLimits()
        self._clock = clock
        self._history_generator = history_generator
        self._sessions: dict[str, DemoSession] = {}
        self._lock = threading.RLock()
        self._history_generation_times: deque[float] = deque()
        self._history_slots = threading.BoundedSemaphore(
            self.limits.max_concurrent_history_generations
        )

    def _cleanup_expired_locked(self, now: float) -> int:
        expired = [
            session_id
            for session_id, session in self._sessions.items()
            if now - session.last_accessed_at >= self.limits.session_ttl_seconds
        ]
        for session_id in expired:
            self._sessions.pop(session_id, None)
        return len(expired)

    def cleanup_expired(self) -> int:
        with self._lock:
            return self._cleanup_expired_locked(self._clock())

    def _get(self, session_id: str, *, touch: bool = True) -> DemoSession:
        if not isinstance(session_id, str) or not session_id:
            raise DemoSessionNotFoundError("Demo session was not found.")
        now = self._clock()
        with self._lock:
            self._cleanup_expired_locked(now)
            session = self._sessions.get(session_id)
            if session is None:
                raise DemoSessionNotFoundError(
                    "Demo session was not found or has expired. Generate a new world."
                )
            if touch:
                session.last_accessed_at = now
            return session

    def create(
        self,
        *,
        map_data: Any,
        num_factions: Any = 4,
        seed: Any = None,
        target_turns: Any = 25,
    ) -> tuple[DemoSession, dict[str, Any]]:
        num_factions = _require_int(
            num_factions,
            "num_factions",
            2,
            self.limits.max_factions,
        )
        target_turns = _require_int(
            target_turns,
            "target_turns",
            1,
            self.limits.max_target_turns,
        )
        seed = _normalize_seed(seed)
        if not isinstance(map_data, dict):
            raise DemoRequestError("map must be a World Builder MapData object.")

        adapter_limits = WorldBuilderMapLimits(
            max_payload_bytes=self.limits.max_payload_bytes,
            max_hexes=self.limits.max_hexes,
            max_regions=self.limits.max_regions,
            max_factions=self.limits.max_factions,
        )
        map_definition = build_world_builder_map_definition(
            map_data,
            num_factions,
            limits=adapter_limits,
            bridge_disconnected_regions=True,
        )

        now = self._clock()
        with self._lock:
            self._cleanup_expired_locked(now)
            if len(self._sessions) >= self.limits.max_sessions:
                raise DemoCapacityError(
                    "The live demo is at capacity. Please try again shortly."
                )

        session_id = uuid4().hex
        map_fingerprint = hashlib.sha256(
            json.dumps(
                {"map": map_definition, "seed": seed},
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()[:20]
        map_name = f"world_builder_demo_{map_fingerprint}"
        with _SIMULATION_RANDOM_LOCK:
            previous_random_state = random.getstate()
            try:
                random.seed(seed)
                MAPS[map_name] = map_definition
                world = create_world(
                    map_name=map_name,
                    num_factions=num_factions,
                    seed=seed,
                    allow_ai_faction_naming=False,
                )
                session_random_state = random.getstate()
            finally:
                MAPS.pop(map_name, None)
                random.setstate(previous_random_state)

        session = DemoSession(
            session_id=session_id,
            world=world,
            target_turns=target_turns,
            rng_state=session_random_state,
            created_at=now,
            last_accessed_at=now,
        )
        with self._lock:
            if len(self._sessions) >= self.limits.max_sessions:
                raise DemoCapacityError(
                    "The live demo is at capacity. Please try again shortly."
                )
            self._sessions[session_id] = session
        return session, _with_session_state(build_observer_snapshot(world), session)

    def state(self, session_id: str) -> dict[str, Any]:
        # Observer reads do not extend the TTL. This keeps anonymous clients
        # from pinning every session slot forever with cheap GET requests.
        session = self._get(session_id, touch=False)
        with session.lock:
            return _with_session_state(build_observer_snapshot(session.world), session)

    def advance(self, session_id: str) -> tuple[dict[str, Any], int]:
        session = self._get(session_id)
        with session.lock:
            if session.world.turn >= self.limits.max_target_turns:
                raise DemoCapacityError(
                    f"This demo has reached the {self.limits.max_target_turns}-turn limit."
                )
            event_count_before = len(session.world.events)
            with _SIMULATION_RANDOM_LOCK:
                previous_random_state = random.getstate()
                try:
                    random.setstate(session.rng_state)
                    run_turn(
                        session.world,
                        randomize_order=True,
                        verbose=False,
                        action_provider=None,
                    )
                    session.rng_state = random.getstate()
                finally:
                    random.setstate(previous_random_state)

            completed_turn_events = session.world.events[event_count_before:]
            session.annual_facts.append(
                record_annual_facts(session.world, completed_turn_events)
            )
            snapshot = _with_session_state(
                build_observer_snapshot(session.world),
                session,
            )
            return snapshot, len(completed_turn_events)

    def generate_history(
        self,
        session_id: str,
        *,
        faction_name: Any,
        length: Any,
    ) -> dict[str, Any]:
        session = self._get(session_id)
        if not isinstance(faction_name, str) or not faction_name:
            raise HistoryRequestError("faction_name must be a non-empty string.")
        if not isinstance(length, str):
            raise HistoryRequestError("length must be abridged, standard, or long.")

        with session.lock:
            cache_key = (
                int(session.world.turn),
                faction_name,
                length,
                HISTORY_PROMPT_VERSION,
                os.getenv("CLASHVERGENCE_AI_MODEL", AI_INTERPRETATION_MODEL),
            )
            cached = session.history_cache.get(cache_key)
            if cached is not None:
                history, model = cached
                return {
                    "history": history,
                    "turn": int(session.world.turn),
                    "faction_name": faction_name,
                    "length": length,
                    "model": model,
                    "cached": True,
                }
            if session.history_generation_count >= self.limits.max_history_generations:
                raise DemoCapacityError(
                    "This demo session has reached its history-generation limit."
                )

            source = build_faction_history_source(
                session.world,
                session.annual_facts,
                faction_name,
                length,
            )
            now = self._clock()
            with self._lock:
                cutoff = now - 60 * 60
                while (
                    self._history_generation_times
                    and self._history_generation_times[0] <= cutoff
                ):
                    self._history_generation_times.popleft()
                if (
                    len(self._history_generation_times)
                    >= self.limits.max_history_generations_per_hour
                ):
                    raise DemoCapacityError(
                        "The live demo has reached its hourly history limit. Please try again later."
                    )
                if not self._history_slots.acquire(blocking=False):
                    raise DemoCapacityError(
                        "The demo's historians are busy. Please try again shortly."
                    )
                # Reserve before making the request because even a failed API
                # response may have consumed provider capacity.
                self._history_generation_times.append(now)
                session.history_generation_count += 1
            try:
                history, model = self._history_generator(source, length=length)
            finally:
                self._history_slots.release()
            session.history_cache[cache_key] = (history, model)
            return {
                "history": history,
                "turn": int(session.world.turn),
                "faction_name": faction_name,
                "length": length,
                "model": model,
                "cached": False,
            }

    def delete(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def session_count(self) -> int:
        with self._lock:
            self._cleanup_expired_locked(self._clock())
            return len(self._sessions)


__all__ = [
    "DemoCapacityError",
    "DemoLimits",
    "DemoRequestError",
    "DemoSession",
    "DemoSessionError",
    "DemoSessionManager",
    "DemoSessionNotFoundError",
]
