"""Plain language:
    Account for every measured change during a conservation run.

Technical role:
    Attach an active auditor to a turn and record typed postings from domain mutations.

Streaming audit journal used by the conservation evaluation harness.

The simulation owns the mutations; this module only observes them.  Core mutation
sites call the module-level ``record_*`` functions, which are no-ops unless a
``ConservationAuditor`` has an active turn.  Keeping the inactive path inert lets
normal simulations retain their existing behaviour.

Resource quantities are measured as integer milliunits. Conversion uses decimal
ROUND_HALF_EVEN at the audit boundary; any difference introduced by a simulation
storage round is an explicit ``quantization`` posting. The invariant layer never
compares floats with an epsilon.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from typing import Any, Iterator, Mapping, Sequence


MILLIUNITS_PER_UNIT = 1000
UNOWNED = "UNOWNED"
WORLD = "WORLD"

POPULATION_SOURCE_SINK_CAUSES = frozenset(
    {
        "external-arrival",
        "demographic-net",
        "combat-loss",
        "shock-loss",
        "unrest-crisis-loss",
        "secession-loss",
    }
)
POPULATION_TRANSFER_CAUSES = frozenset(
    {
        "migration",
        "expansion-transfer",
    }
)
FOOD_CAUSES = frozenset(
    {
        "production",
        "consumption",
        "spoilage",
        "overflow",
        "capacity-clip",
        "abandonment-discard",
        "quantization",
    }
)
STOCKPILE_CAUSES = frozenset(
    {
        "stockpile-fill",
        "stockpile-draw",
        "spoilage",
        "capacity-clip",
        "military-consumption",
        "quantization",
    }
)
ESTABLISHED_RESOURCE_CAUSES = frozenset(
    {
        "growth",
        "decay",
        "diffusion",
        "development",
    }
)
TREASURY_CAUSES = frozenset(
    {
        "income",
        "minted-grant",
        "refund",
        "cost",
        "penalty",
        "maintenance",
        "treasury-transfer",
        "retirement-sink",
        "quantization",
    }
)


class AuditStateError(RuntimeError):
    """Raised when the audit lifecycle is used out of order."""


def to_milliunits(value: Any) -> int:
    """Convert a finite numeric value to the declared integer storage unit.

    Values with more than three decimal places are rounded once at the audit
    boundary.  This is unit conversion, not a comparison tolerance.
    """

    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Not a numeric resource quantity: {value!r}") from exc
    if not decimal_value.is_finite():
        raise ValueError(f"Resource quantity must be finite: {value!r}")
    return int(
        (decimal_value * MILLIUNITS_PER_UNIT).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_EVEN,
        )
    )


def owner_account(owner: str | None) -> str:
    return owner if owner is not None else UNOWNED


@dataclass(frozen=True)
class AuditPosting:
    turn: int
    phase: str
    invariant_id: str
    account: str
    delta: int
    cause: str
    faction: str
    region: str | None = None
    commodity: str | None = None
    transaction_id: str | None = None
    counterpart: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OwnershipTransition:
    turn: int
    phase: str
    transaction_id: str
    region: str
    previous_owner: str
    new_owner: str
    population: int
    cause: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TradeTransaction:
    turn: int
    phase: str
    transaction_id: str
    commodity: str
    quantity_milliunits: int
    exporter: str
    importer: str
    exporter_region: str | None = None
    importer_region: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InvariantViolation:
    seed: str
    config: str
    turn: int
    invariant_id: str
    account: str
    faction: str
    region: str | None
    commodity: str | None
    phase: str
    opening: Any
    postings: Any
    closing: Any
    residual: Any
    message: str
    transaction_id: str | None = None

    @property
    def occurrence_key(self) -> tuple[str, int, str, str, str | None, str | None]:
        """The stable occurrence identity required by the evaluation contract."""

        return (
            self.seed,
            self.turn,
            self.invariant_id,
            self.account,
            self.commodity,
            self.region,
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # ``config`` remains the convenient in-process attribute while the
        # serialized alias matches the frozen evaluation contract verbatim.
        data["config_id"] = self.config
        data["resource_type"] = self.commodity
        data["region_id"] = self.region
        data["occurrence_key"] = list(self.occurrence_key)
        return data


@dataclass(frozen=True)
class TurnSnapshot:
    turn: int
    population: Mapping[str, int]
    owners: Mapping[str, str]
    food: Mapping[str, int]
    raw_stockpiles: Mapping[tuple[str, str], int]
    produced_stockpiles: Mapping[tuple[str, str], int]
    established: Mapping[tuple[str, str], int]
    treasuries: Mapping[str, int]


_ACTIVE_AUDITOR: ContextVar[ConservationAuditor | None] = ContextVar(
    "clashvergence_conservation_auditor",
    default=None,
)


class ConservationAuditor:
    """Capture causal postings and reconcile them against world snapshots."""

    def __init__(self, *, seed: str, config: str) -> None:
        if not seed:
            raise ValueError("seed is required for reconstructable violation records")
        if not config:
            raise ValueError("config is required for reconstructable violation records")
        self.seed = str(seed)
        self.config = str(config)
        self.postings: list[AuditPosting] = []
        self.ownership_transitions: list[OwnershipTransition] = []
        self.trade_transactions: list[TradeTransaction] = []
        self.violations: list[InvariantViolation] = []
        self.completed_audited_world_turns = 0
        self._initial_region_names: tuple[str, ...] | None = None
        self._initial_topology: tuple[tuple[str, tuple[str, ...]], ...] | None = None
        self._initial_endowments: dict[str, tuple[tuple[str, tuple[tuple[str, Any], ...]], ...]] | None = None
        self._opening: TurnSnapshot | None = None
        self._world_identity: int | None = None
        self._active_turn: int | None = None
        self._phase = "turn"
        self._token: Token | None = None
        self._sequence = 0
        self._turn_posting_start = 0
        self._turn_transition_start = 0
        self._turn_trade_start = 0

    def start_run(self, world: Any) -> None:
        """Freeze topology and endowments before the first measured turn."""

        if self._initial_region_names is not None:
            if id(world) != self._world_identity:
                raise AuditStateError("An auditor cannot be reused for a different world")
            return
        self._world_identity = id(world)
        self._initial_region_names = tuple(sorted(str(name) for name in world.regions))
        self._initial_topology = _snapshot_topology(world)
        self._initial_endowments = _snapshot_endowments(world)

    def start_turn(self, world: Any, turn: int | None = None) -> TurnSnapshot:
        """Seal the opening state and activate the process-local audit sink."""

        if self._opening is not None:
            raise AuditStateError("finish_turn must be called before starting another turn")
        self.start_run(world)
        if id(world) != self._world_identity:
            raise AuditStateError("Turn world does not match the frozen run world")
        if _ACTIVE_AUDITOR.get() is not None:
            raise AuditStateError("Another conservation auditor is already active")

        resolved_turn = int(world.turn if turn is None else turn)
        self._active_turn = resolved_turn
        self._opening = _snapshot_turn(world, resolved_turn)
        self._phase = "turn"
        self._turn_posting_start = len(self.postings)
        self._turn_transition_start = len(self.ownership_transitions)
        self._turn_trade_start = len(self.trade_transactions)
        self._token = _ACTIVE_AUDITOR.set(self)
        return self._opening

    def finish_turn(
        self,
        world: Any,
        turn: int | None = None,
    ) -> list[InvariantViolation]:
        """Seal closing state, run every invariant, and retain all failures."""

        if self._opening is None or self._active_turn is None:
            raise AuditStateError("start_turn must be called before finish_turn")
        if id(world) != self._world_identity:
            raise AuditStateError("Turn world does not match the frozen run world")
        if turn is not None and int(turn) != self._active_turn:
            raise AuditStateError(
                f"finish_turn turn {int(turn)} does not match active turn "
                f"{self._active_turn}"
            )

        violation_start = len(self.violations)
        try:
            closing = _snapshot_turn(world, self._active_turn)
            from src.evaluation.invariants import evaluate_turn

            evaluated = evaluate_turn(
                    auditor=self,
                    world=world,
                    opening=self._opening,
                    closing=closing,
                    turn_postings=self.postings[self._turn_posting_start :],
                    turn_transitions=self.ownership_transitions[self._turn_transition_start :],
                    turn_trades=self.trade_transactions[self._turn_trade_start :],
                )
            known_keys = {violation.occurrence_key for violation in self.violations}
            for violation in evaluated:
                if violation.occurrence_key not in known_keys:
                    self.violations.append(violation)
                    known_keys.add(violation.occurrence_key)
            self.completed_audited_world_turns += 1
            return self.violations[violation_start:]
        finally:
            if self._token is not None:
                _ACTIVE_AUDITOR.reset(self._token)
            self._token = None
            self._opening = None
            self._active_turn = None
            self._phase = "turn"

    @contextmanager
    def turn(self, world: Any, turn: int | None = None) -> Iterator[ConservationAuditor]:
        """Runner-friendly lifecycle: ``with auditor.turn(world): run_turn(world)``."""

        self.start_turn(world, turn=turn)
        try:
            yield self
        except BaseException:
            self.abort_turn()
            raise
        else:
            self.finish_turn(world)

    def abort_turn(self) -> None:
        """Deactivate an incomplete turn without counting it in the denominator."""

        if self._token is not None:
            _ACTIVE_AUDITOR.reset(self._token)
        del self.postings[self._turn_posting_start :]
        del self.ownership_transitions[self._turn_transition_start :]
        del self.trade_transactions[self._turn_trade_start :]
        self._token = None
        self._opening = None
        self._active_turn = None
        self._phase = "turn"

    def completed_journal(self) -> tuple[AuditPosting, ...]:
        """Return the completed postings currently waiting for publication."""

        if self._opening is not None or self._active_turn is not None:
            raise AuditStateError("Cannot inspect the journal during an active audit turn")
        return tuple(self.postings)

    def discard_completed_journal(self) -> None:
        """Release journal state after a durable consumer has taken it.

        Invariant evaluation uses only the current turn's postings, transitions,
        and trades.  A long-run worker can therefore serialize completed postings
        incrementally and keep memory bounded without changing what is audited or
        the byte order of the published posting stream.
        """

        if self._opening is not None or self._active_turn is not None:
            raise AuditStateError("Cannot drain an active audit turn")
        self.postings.clear()
        self.ownership_transitions.clear()
        self.trade_transactions.clear()
        self._turn_posting_start = 0
        self._turn_transition_start = 0
        self._turn_trade_start = 0

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        previous = self._phase
        self._phase = str(name)
        try:
            yield
        finally:
            self._phase = previous

    def next_transaction_id(self, kind: str) -> str:
        self._sequence += 1
        return f"{self.seed}:{self.config}:{self._active_turn}:{kind}:{self._sequence}"

    def add_posting(
        self,
        *,
        invariant_id: str,
        account: str,
        delta: int,
        cause: str,
        faction: str,
        region: str | None = None,
        commodity: str | None = None,
        transaction_id: str | None = None,
        counterpart: str | None = None,
        details: Mapping[str, Any] | None = None,
        phase: str | None = None,
    ) -> None:
        if self._active_turn is None:
            raise AuditStateError("Cannot add a posting outside an active turn")
        self.postings.append(
            AuditPosting(
                turn=self._active_turn,
                phase=phase or self._phase,
                invariant_id=invariant_id,
                account=account,
                delta=int(delta),
                cause=str(cause),
                faction=str(faction),
                region=region,
                commodity=commodity,
                transaction_id=transaction_id,
                counterpart=counterpart,
                details=dict(details or {}),
            )
        )

    def record_population_change(
        self,
        *,
        region: str,
        faction: str | None,
        delta: int,
        cause: str,
        phase: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.add_posting(
            invariant_id="population-ledger",
            account=f"region:{region}",
            delta=int(delta),
            cause=cause,
            faction=owner_account(faction),
            region=region,
            phase=phase,
            details=details,
        )

    def record_population_transfer(
        self,
        *,
        source_region: str,
        source_faction: str | None,
        target_region: str,
        target_faction: str | None,
        amount: int,
        cause: str,
        phase: str | None = None,
    ) -> None:
        transaction_id = self.next_transaction_id("population")
        source_account = f"region:{source_region}"
        target_account = f"region:{target_region}"
        self.add_posting(
            invariant_id="population-ledger",
            account=source_account,
            delta=-int(amount),
            cause=cause,
            faction=owner_account(source_faction),
            region=source_region,
            transaction_id=transaction_id,
            counterpart=target_account,
            phase=phase,
        )
        self.add_posting(
            invariant_id="population-ledger",
            account=target_account,
            delta=int(amount),
            cause=cause,
            faction=owner_account(target_faction),
            region=target_region,
            transaction_id=transaction_id,
            counterpart=source_account,
            phase=phase,
        )

    def record_ownership_transition(
        self,
        *,
        region: str,
        previous_owner: str | None,
        new_owner: str | None,
        population: int,
        cause: str,
        phase: str | None = None,
    ) -> None:
        if previous_owner == new_owner:
            return
        transaction_id = self.next_transaction_id("territory")
        resolved_phase = phase or self._phase
        previous_account = owner_account(previous_owner)
        new_account = owner_account(new_owner)
        self.ownership_transitions.append(
            OwnershipTransition(
                turn=int(self._active_turn),
                phase=resolved_phase,
                transaction_id=transaction_id,
                region=region,
                previous_owner=previous_account,
                new_owner=new_account,
                population=int(population),
                cause=cause,
            )
        )
        self.add_posting(
            invariant_id="territory-partition",
            account=previous_account,
            delta=-1,
            cause=cause,
            faction=previous_account,
            region=region,
            transaction_id=transaction_id,
            counterpart=new_account,
            phase=resolved_phase,
        )
        self.add_posting(
            invariant_id="territory-partition",
            account=new_account,
            delta=1,
            cause=cause,
            faction=new_account,
            region=region,
            transaction_id=transaction_id,
            counterpart=previous_account,
            phase=resolved_phase,
        )

    def record_food_component(
        self,
        *,
        region: str,
        faction: str | None,
        delta_milliunits: int,
        cause: str,
        phase: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        if delta_milliunits == 0:
            return
        self.add_posting(
            invariant_id="local-food-ledger",
            account=f"region:{region}:food",
            delta=delta_milliunits,
            cause=cause,
            faction=owner_account(faction),
            region=region,
            commodity="food",
            phase=phase,
            details=details,
        )

    def record_stockpile_stages(
        self,
        *,
        faction: str,
        commodity: str,
        stockpile_kind: str,
        stages: Sequence[tuple[str, Any]],
        phase: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Post exact milliunit deltas between named conceptual stages.

        ``stages`` begins with ``("opening", value)`` and then uses only the
        closed cause vocabulary. A final ``quantization`` stage records any
        difference between the conceptual balance and the stored value, so the
        integer ledger telescopes without an epsilon.
        """

        if len(stages) < 2 or stages[0][0] != "opening":
            raise ValueError("stockpile stages must begin with an opening value")
        previous = to_milliunits(stages[0][1])
        account = f"faction:{faction}:{stockpile_kind}:{commodity}"
        for cause, value in stages[1:]:
            current = to_milliunits(value)
            delta = current - previous
            if delta:
                self.add_posting(
                    invariant_id="faction-stockpile-ledger",
                    account=account,
                    delta=delta,
                    cause=cause,
                    faction=faction,
                    commodity=commodity,
                    phase=phase,
                    details={"stockpile_kind": stockpile_kind, **dict(details or {})},
                )
            previous = current

    def record_established_change(
        self,
        *,
        region: str,
        commodity: str,
        faction: str | None,
        before: Any,
        after: Any,
        cause: str,
        phase: str | None = None,
    ) -> None:
        delta = to_milliunits(after) - to_milliunits(before)
        if delta == 0:
            return
        self.add_posting(
            invariant_id="resource-endowment-integrity",
            account=f"region:{region}:established:{commodity}",
            delta=delta,
            cause=cause,
            faction=owner_account(faction),
            region=region,
            commodity=commodity,
            phase=phase,
        )

    def record_trade(
        self,
        *,
        exporter: str,
        importer: str,
        commodity: str,
        quantity: Any,
        exporter_region: str | None = None,
        importer_region: str | None = None,
        phase: str | None = None,
    ) -> None:
        quantity_milliunits = to_milliunits(quantity)
        transaction_id = self.next_transaction_id("trade")
        resolved_phase = phase or self._phase
        transaction = TradeTransaction(
            turn=int(self._active_turn),
            phase=resolved_phase,
            transaction_id=transaction_id,
            commodity=commodity,
            quantity_milliunits=quantity_milliunits,
            exporter=exporter,
            importer=importer,
            exporter_region=exporter_region,
            importer_region=importer_region,
        )
        self.trade_transactions.append(transaction)
        self.add_posting(
            invariant_id="trade-pairing",
            account=f"faction:{exporter}:exports:{commodity}",
            delta=-quantity_milliunits,
            cause="export",
            faction=exporter,
            commodity=commodity,
            transaction_id=transaction_id,
            counterpart=importer,
            phase=resolved_phase,
        )
        self.add_posting(
            invariant_id="trade-pairing",
            account=f"faction:{importer}:imports:{commodity}",
            delta=quantity_milliunits,
            cause="import",
            faction=importer,
            commodity=commodity,
            transaction_id=transaction_id,
            counterpart=exporter,
            phase=resolved_phase,
        )

    def record_treasury_change(
        self,
        *,
        account: str,
        faction: str,
        before: Any,
        after: Any,
        cause: str,
        phase: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        delta = to_milliunits(after) - to_milliunits(before)
        if delta == 0:
            return
        self.add_posting(
            invariant_id="treasury-ledger",
            account=account,
            delta=delta,
            cause=cause,
            faction=faction,
            commodity="currency",
            phase=phase,
            details=details,
        )

    def record_treasury_transfer(
        self,
        *,
        source_account: str,
        source_faction: str,
        target_account: str,
        target_faction: str,
        amount: Any,
        phase: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        quantity = to_milliunits(amount)
        if quantity == 0:
            return
        transaction_id = self.next_transaction_id("treasury")
        self.add_posting(
            invariant_id="treasury-ledger",
            account=source_account,
            delta=-quantity,
            cause="treasury-transfer",
            faction=source_faction,
            commodity="currency",
            transaction_id=transaction_id,
            counterpart=target_account,
            phase=phase,
            details=details,
        )
        self.add_posting(
            invariant_id="treasury-ledger",
            account=target_account,
            delta=quantity,
            cause="treasury-transfer",
            faction=target_faction,
            commodity="currency",
            transaction_id=transaction_id,
            counterpart=source_account,
            phase=phase,
            details=details,
        )
    def summary(self) -> dict[str, Any]:
        """Return raw counts, exact denominator, and declared per-1,000 rates."""

        counts: dict[str, int] = {}
        for violation in self.violations:
            counts[violation.invariant_id] = counts.get(violation.invariant_id, 0) + 1
        from src.evaluation.invariants import INVARIANT_DEFINITIONS

        invariant_ids = sorted(set(INVARIANT_DEFINITIONS) | set(counts))
        denominator = self.completed_audited_world_turns
        by_invariant = {}
        for invariant_id in invariant_ids:
            count = counts.get(invariant_id, 0)
            by_invariant[invariant_id] = {
                "violation_count": count,
                "completed_audited_turns": denominator,
                "completed_audited_world_turns": denominator,
                "violations_per_1000_turns": (
                    float(Decimal(count * 1000) / Decimal(denominator))
                    if denominator
                    else None
                ),
            }
        return {
            "seed": self.seed,
            "config": self.config,
            "completed_audited_turns": denominator,
            "completed_audited_world_turns": denominator,
            "violation_count": len(self.violations),
            "violations_per_1000_turns": (
                float(Decimal(len(self.violations) * 1000) / Decimal(denominator))
                if denominator
                else None
            ),
            "by_invariant": by_invariant,
            "violations": [violation.to_dict() for violation in self.violations],
        }


def get_active_auditor() -> ConservationAuditor | None:
    return _ACTIVE_AUDITOR.get()


@contextmanager
def audit_phase(name: str) -> Iterator[None]:
    auditor = get_active_auditor()
    if auditor is None:
        yield
        return
    with auditor.phase(name):
        yield


def record_population_change(
    region: Any,
    delta: int,
    *,
    cause: str,
    phase: str | None = None,
    actor_faction: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None and delta:
        auditor.record_population_change(
            region=str(region.name),
            faction=getattr(region, "owner", None),
            delta=int(delta),
            cause=cause,
            phase=phase,
            details={"actor_faction": actor_faction} if actor_faction else None,
        )


def record_population_transfer(
    source: Any,
    target: Any,
    amount: int,
    *,
    cause: str,
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None and amount:
        auditor.record_population_transfer(
            source_region=str(source.name),
            source_faction=getattr(source, "owner", None),
            target_region=str(target.name),
            target_faction=getattr(target, "owner", None),
            amount=int(amount),
            cause=cause,
            phase=phase,
        )


def record_ownership_transition(
    region: Any,
    previous_owner: str | None,
    new_owner: str | None,
    *,
    cause: str,
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_ownership_transition(
            region=str(region.name),
            previous_owner=previous_owner,
            new_owner=new_owner,
            population=int(region.population),
            cause=cause,
            phase=phase,
        )


def record_food_transition(
    region: Any,
    stages: Sequence[tuple[str, Any]],
    *,
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is None:
        return
    if len(stages) < 2 or stages[0][0] != "opening":
        raise ValueError("food stages must begin with an opening value")
    previous = to_milliunits(stages[0][1])
    for cause, value in stages[1:]:
        current = to_milliunits(value)
        auditor.record_food_component(
            region=str(region.name),
            faction=getattr(region, "owner", None),
            delta_milliunits=current - previous,
            cause=cause,
            phase=phase,
        )
        previous = current


def record_stockpile_stages(
    *,
    faction: str,
    commodity: str,
    stockpile_kind: str,
    stages: Sequence[tuple[str, Any]],
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_stockpile_stages(
            faction=faction,
            commodity=commodity,
            stockpile_kind=stockpile_kind,
            stages=stages,
            phase=phase,
        )


def record_established_change(
    region: Any,
    commodity: str,
    before: Any,
    after: Any,
    *,
    cause: str,
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_established_change(
            region=str(region.name),
            commodity=commodity,
            faction=getattr(region, "owner", None),
            before=before,
            after=after,
            cause=cause,
            phase=phase,
        )


def record_trade(
    *,
    exporter: str,
    importer: str,
    commodity: str,
    quantity: Any,
    exporter_region: str | None = None,
    importer_region: str | None = None,
    phase: str | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_trade(
            exporter=exporter,
            importer=importer,
            commodity=commodity,
            quantity=quantity,
            exporter_region=exporter_region,
            importer_region=importer_region,
            phase=phase,
        )


def faction_treasury_account(faction_name: str) -> str:
    return f"faction:{faction_name}:treasury"


def subfaction_treasury_account(subfaction_id: str) -> str:
    return f"subfaction:{subfaction_id}:treasury"


def record_treasury_change(
    *,
    account: str,
    faction: str,
    before: Any,
    after: Any,
    cause: str,
    phase: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_treasury_change(
            account=account,
            faction=faction,
            before=before,
            after=after,
            cause=cause,
            phase=phase,
            details=details,
        )


def record_faction_treasury_change(
    faction_name: str,
    before: Any,
    after: Any,
    *,
    cause: str,
    phase: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    record_treasury_change(
        account=faction_treasury_account(faction_name),
        faction=faction_name,
        before=before,
        after=after,
        cause=cause,
        phase=phase,
        details=details,
    )


def record_subfaction_treasury_change(
    subfaction_id: str,
    parent_faction: str,
    before: Any,
    after: Any,
    *,
    cause: str,
    phase: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    record_treasury_change(
        account=subfaction_treasury_account(subfaction_id),
        faction=parent_faction,
        before=before,
        after=after,
        cause=cause,
        phase=phase,
        details=details,
    )


def record_treasury_transfer(
    *,
    source_account: str,
    source_faction: str,
    target_account: str,
    target_faction: str,
    amount: Any,
    phase: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    auditor = get_active_auditor()
    if auditor is not None:
        auditor.record_treasury_transfer(
            source_account=source_account,
            source_faction=source_faction,
            target_account=target_account,
            target_faction=target_faction,
            amount=amount,
            phase=phase,
            details=details,
        )


def _snapshot_turn(world: Any, turn: int) -> TurnSnapshot:
    population: dict[str, int] = {}
    owners: dict[str, str] = {}
    food: dict[str, int] = {}
    established: dict[tuple[str, str], int] = {}
    for region_name, region in world.regions.items():
        name = str(region_name)
        population[name] = region.population
        owners[name] = owner_account(region.owner)
        food[name] = to_milliunits(region.food_stored)
        for commodity, value in (region.resource_established or {}).items():
            established[(name, str(commodity))] = to_milliunits(value)

    raw_stockpiles: dict[tuple[str, str], int] = {}
    produced_stockpiles: dict[tuple[str, str], int] = {}
    treasuries: dict[str, int] = {}
    for faction_name, faction in world.factions.items():
        resolved_faction_name = str(faction_name)
        treasuries[faction_treasury_account(resolved_faction_name)] = to_milliunits(faction.treasury)
        for subfaction in getattr(faction, "subfactions", ()) or ():
            treasuries[subfaction_treasury_account(str(subfaction.subfaction_id))] = to_milliunits(
                subfaction.treasury
            )
        for commodity, value in (faction.resource_stockpiles or {}).items():
            raw_stockpiles[(str(faction_name), str(commodity))] = to_milliunits(value)
        for commodity, value in (faction.produced_good_stockpiles or {}).items():
            produced_stockpiles[(str(faction_name), str(commodity))] = to_milliunits(value)
    return TurnSnapshot(
        turn=turn,
        population=population,
        owners=owners,
        food=food,
        raw_stockpiles=raw_stockpiles,
        produced_stockpiles=produced_stockpiles,
        established=established,
        treasuries=treasuries,
    )


def _snapshot_topology(world: Any) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple(
        (str(name), tuple(sorted(str(neighbor) for neighbor in region.neighbors)))
        for name, region in sorted(world.regions.items(), key=lambda item: str(item[0]))
    )


def _freeze_mapping(mapping: Mapping[str, Any] | None) -> tuple[tuple[str, Any], ...]:
    return tuple(sorted((str(key), value) for key, value in (mapping or {}).items()))


def _snapshot_endowments(
    world: Any,
) -> dict[str, tuple[tuple[str, tuple[tuple[str, Any], ...]], ...]]:
    return {
        str(region_name): tuple(
            (
                field_name,
                _freeze_mapping(getattr(region, field_name, None)),
            )
            for field_name in (
                "resource_fixed_endowments",
                "resource_wild_endowments",
                "resource_suitability",
            )
        )
        for region_name, region in sorted(world.regions.items(), key=lambda item: str(item[0]))
    }
