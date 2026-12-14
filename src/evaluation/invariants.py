"""Plain language:
    Identify simulation state that violates the accounting rules.

Technical role:
    Check independent opening and closing snapshots against typed changes and contract
    limits.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping, Sequence

from src.evaluation.audit import (
    ESTABLISHED_RESOURCE_CAUSES,
    FOOD_CAUSES,
    POPULATION_SOURCE_SINK_CAUSES,
    POPULATION_TRANSFER_CAUSES,
    STOCKPILE_CAUSES,
    TREASURY_CAUSES,
    UNOWNED,
    WORLD,
    AuditPosting,
    InvariantViolation,
    OwnershipTransition,
    TradeTransaction,
    TurnSnapshot,
    _snapshot_endowments,
    _snapshot_topology,
    owner_account,
    to_milliunits,
)


INVARIANT_DEFINITIONS: dict[str, str] = {
    "population-ledger": (
        "For every region, closing population equals opening population plus declared "
        "external arrivals and demographic net change, minus declared combat, shock, "
        "unrest, and secession losses, plus transfers in and minus transfers out. Transfers "
        "pair exactly, and owner changes reclassify the entire current region population."
    ),
    "territory-partition": (
        "The frozen region set is partitioned exactly once among current faction IDs and "
        "UNOWNED; each owner transition is a paired one-region debit and credit, and the "
        "canonical adjacency topology is immutable."
    ),
    "resource-endowment-integrity": (
        "Fixed endowments, wild endowments, and suitability remain byte/value identical "
        "to their frozen turn-zero mappings. Each cultivated-resource delta has a declared "
        "cause and remains between zero and suitability."
    ),
    "local-food-ledger": (
        "Closing food equals opening food plus production minus consumed food, spoilage, "
        "overflow, capacity clipping, and abandonment discard, in integer milliunits."
    ),
    "faction-stockpile-ledger": (
        "For every faction and commodity, closing stock equals opening stock plus fill "
        "minus draw, spoilage, capacity clipping, and explicit use, in integer milliunits."
    ),
    "trade-pairing": (
        "For every commodity and transaction, exported milliunits equal imported milliunits "
        "with the same source, destination, and transaction ID."
    ),
    "treasury-ledger": (
        "Each faction and nested subfaction treasury closes from declared income, grants, "
        "refunds, costs, penalties, maintenance, paired transfers, and retirement sinks."
    ),
}

CAUSE_SIGN_RULES: dict[str, dict[str, frozenset[str]]] = {
    "population-ledger": {
        "positive": frozenset({"external-arrival"}),
        "negative": frozenset(
            {"combat-loss", "shock-loss", "unrest-crisis-loss", "secession-loss"}
        ),
    },
    "local-food-ledger": {
        "positive": frozenset({"production"}),
        "negative": frozenset(
            {
                "consumption",
                "spoilage",
                "overflow",
                "capacity-clip",
                "abandonment-discard",
            }
        ),
    },
    "faction-stockpile-ledger": {
        "positive": frozenset({"stockpile-fill"}),
        "negative": frozenset(
            {"stockpile-draw", "spoilage", "capacity-clip", "military-consumption"}
        ),
    },
    "resource-endowment-integrity": {
        "positive": frozenset({"growth", "diffusion", "development"}),
        "negative": frozenset({"decay"}),
    },
    "treasury-ledger": {
        "positive": frozenset({"income", "minted-grant", "refund"}),
        "negative": frozenset({"cost", "penalty", "maintenance", "retirement-sink"}),
    },
}


def evaluate_turn(
    *,
    auditor: Any,
    world: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    turn_postings: Sequence[AuditPosting],
    turn_transitions: Sequence[OwnershipTransition],
    turn_trades: Sequence[TradeTransaction],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    violations.extend(_check_topology(auditor, world, opening.turn))
    violations.extend(_check_population(auditor, world, opening, closing, turn_postings, turn_transitions))
    violations.extend(_check_territory(auditor, world, opening, closing, turn_postings, turn_transitions))
    violations.extend(_check_endowments(auditor, world, opening.turn))
    violations.extend(_check_established(auditor, world, opening, closing, turn_postings))
    violations.extend(_check_food(auditor, opening, closing, turn_postings))
    violations.extend(_check_stockpiles(auditor, opening, closing, turn_postings))
    violations.extend(_check_trade(auditor, opening.turn, turn_postings, turn_trades))
    violations.extend(_check_treasuries(auditor, opening, closing, turn_postings))
    return sorted(violations, key=lambda item: item.occurrence_key)


def _violation(
    auditor: Any,
    *,
    turn: int,
    invariant_id: str,
    account: str,
    faction: str = WORLD,
    region: str | None = None,
    commodity: str | None = None,
    phase: str = "turn_boundary",
    opening: Any = None,
    postings: Any = None,
    closing: Any = None,
    residual: Any = None,
    message: str,
    transaction_id: str | None = None,
) -> InvariantViolation:
    return InvariantViolation(
        seed=auditor.seed,
        config=auditor.config,
        turn=turn,
        invariant_id=invariant_id,
        account=account,
        faction=faction,
        region=region,
        commodity=commodity,
        phase=phase,
        opening=opening,
        postings=postings,
        closing=closing,
        residual=residual,
        message=message,
        transaction_id=transaction_id,
    )


def _posting_sum(
    postings: Iterable[AuditPosting],
    *,
    invariant_id: str,
    account: str,
) -> int:
    return sum(
        posting.delta
        for posting in postings
        if posting.invariant_id == invariant_id and posting.account == account
    )


def _posting_details(
    postings: Iterable[AuditPosting],
    *,
    invariant_id: str,
    account: str,
) -> list[dict[str, Any]]:
    return [
        posting.to_dict()
        for posting in postings
        if posting.invariant_id == invariant_id and posting.account == account
    ]


def _posting_has_wrong_sign(
    posting: AuditPosting,
    *,
    positive_causes: frozenset[str],
    negative_causes: frozenset[str],
) -> bool:
    return (
        posting.cause in positive_causes and posting.delta < 0
    ) or (
        posting.cause in negative_causes and posting.delta > 0
    )


def _transaction_source_faction(
    postings: Sequence[AuditPosting],
    *,
    fallback: str = WORLD,
) -> str:
    """Identify the source-side faction for an actionable transfer failure."""

    for posting in postings:
        if posting.delta < 0:
            return posting.faction
    if postings:
        return postings[0].faction
    return fallback


def _check_topology(auditor: Any, world: Any, turn: int) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    current_names = tuple(sorted(str(name) for name in world.regions))
    if current_names != auditor._initial_region_names:
        violations.append(
            _violation(
                auditor,
                turn=turn,
                invariant_id="territory-partition",
                account="world:region_set",
                opening=list(auditor._initial_region_names or ()),
                closing=list(current_names),
                residual={
                    "added": sorted(set(current_names) - set(auditor._initial_region_names or ())),
                    "removed": sorted(set(auditor._initial_region_names or ()) - set(current_names)),
                },
                message="The runtime region-key set changed after the run baseline was frozen.",
            )
        )
    current_topology = _snapshot_topology(world)
    if current_topology != auditor._initial_topology:
        violations.append(
            _violation(
                auditor,
                turn=turn,
                invariant_id="territory-partition",
                account="world:adjacency",
                opening=auditor._initial_topology,
                closing=current_topology,
                residual="changed",
                message="Canonical adjacency changed after the run baseline was frozen.",
            )
        )
    return violations


def _check_population(
    auditor: Any,
    world: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
    transitions: Sequence[OwnershipTransition],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    population_postings = [p for p in postings if p.invariant_id == "population-ledger"]
    valid_causes = POPULATION_SOURCE_SINK_CAUSES | POPULATION_TRANSFER_CAUSES
    for posting in population_postings:
        if posting.cause not in valid_causes:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=f"invalid-cause:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Population posting used undeclared cause {posting.cause!r}.",
                    transaction_id=posting.transaction_id,
                )
            )
        elif _posting_has_wrong_sign(
            posting,
            positive_causes=CAUSE_SIGN_RULES["population-ledger"]["positive"],
            negative_causes=CAUSE_SIGN_RULES["population-ledger"]["negative"],
        ):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=f"invalid-sign:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Population cause {posting.cause!r} has the wrong sign.",
                    transaction_id=posting.transaction_id,
                )
            )

    for region in sorted(set(opening.population) | set(closing.population)):
        account = f"region:{region}"
        before = opening.population.get(region, 0)
        after = closing.population.get(region, 0)
        delta = _posting_sum(population_postings, invariant_id="population-ledger", account=account)
        if type(after) is not int or after < 0:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=f"{account}:domain",
                    faction=closing.owners.get(region, WORLD),
                    region=region,
                    opening=before,
                    closing=after,
                    residual=after,
                    message="Population must be a nonnegative integer.",
                )
            )
        if region in world.regions:
            region_object = world.regions[region]
            for composition_name, composition in (
                ("ethnicity", region_object.ethnic_composition),
                ("religion", region_object.religious_composition),
            ):
                if not composition:
                    continue
                values_are_valid = all(type(value) is int and value >= 0 for value in composition.values())
                composition_total = sum(composition.values()) if values_are_valid else None
                if not values_are_valid or composition_total != after:
                    violations.append(
                        _violation(
                            auditor,
                            turn=opening.turn,
                            invariant_id="population-ledger",
                            account=f"region:{region}:{composition_name}-composition",
                            faction=closing.owners.get(region, WORLD),
                            region=region,
                            opening=before,
                            closing=dict(sorted(composition.items())),
                            residual=(composition_total - after if composition_total is not None and isinstance(after, int) else "invalid_counts"),
                            message=(
                                f"Nonempty {composition_name} counts must be nonnegative integers "
                                "summing exactly to region population."
                            ),
                        )
                    )
        residual = after - (before + delta) if isinstance(after, int) and isinstance(before, int) else "non_integer"
        if residual != 0:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=account,
                    faction=closing.owners.get(region, opening.owners.get(region, WORLD)),
                    region=region,
                    opening=before,
                    postings=_posting_details(population_postings, invariant_id="population-ledger", account=account),
                    closing=after,
                    residual=residual,
                    message="Region population changed without an equal closed-vocabulary posting.",
                )
            )

    world_opening = sum(value for value in opening.population.values() if isinstance(value, int))
    world_closing = sum(value for value in closing.population.values() if isinstance(value, int))
    world_postings = sum(posting.delta for posting in population_postings)
    world_residual = world_closing - (world_opening + world_postings)
    if world_residual:
        violations.append(
            _violation(
                auditor,
                turn=opening.turn,
                invariant_id="population-ledger",
                account="world:population",
                opening=world_opening,
                postings=world_postings,
                closing=world_closing,
                residual=world_residual,
                message="World population did not reconcile with declared sources, sinks, and transfers.",
            )
        )

    transfer_groups: dict[str, list[AuditPosting]] = defaultdict(list)
    for posting in population_postings:
        if posting.cause in POPULATION_TRANSFER_CAUSES:
            transfer_groups[str(posting.transaction_id)].append(posting)
    for transaction_id, group in sorted(transfer_groups.items()):
        valid = (
            transaction_id != "None"
            and len(group) == 2
            and sum(item.delta for item in group) == 0
            and {1 if item.delta > 0 else -1 if item.delta < 0 else 0 for item in group} == {-1, 1}
            and group[0].cause == group[1].cause
            and group[0].account != group[1].account
            and group[0].counterpart == group[1].account
            and group[1].counterpart == group[0].account
        )
        if not valid:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=f"population-transfer:{transaction_id}",
                    faction=_transaction_source_faction(group),
                    postings=[posting.to_dict() for posting in group],
                    residual=sum(posting.delta for posting in group),
                    message="Population transfer does not contain one equal debit and credit.",
                    transaction_id=None if transaction_id == "None" else transaction_id,
                )
            )

    # Reconcile population by owner, including ownership reclassification at the
    # population observed at the exact transition point.
    faction_opening: Counter[str] = Counter()
    faction_closing: Counter[str] = Counter()
    for region, population in opening.population.items():
        if isinstance(population, int):
            faction_opening[opening.owners.get(region, UNOWNED)] += population
    for region, population in closing.population.items():
        if isinstance(population, int):
            faction_closing[closing.owners.get(region, UNOWNED)] += population
    faction_delta: Counter[str] = Counter()
    for posting in population_postings:
        faction_delta[posting.faction] += posting.delta
    for transition in transitions:
        faction_delta[transition.previous_owner] -= transition.population
        faction_delta[transition.new_owner] += transition.population
    for faction in sorted(set(faction_opening) | set(faction_closing) | set(faction_delta)):
        expected = faction_opening[faction] + faction_delta[faction]
        residual = faction_closing[faction] - expected
        if residual:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="population-ledger",
                    account=f"faction:{faction}:population",
                    faction=faction,
                    opening=faction_opening[faction],
                    postings=faction_delta[faction],
                    closing=faction_closing[faction],
                    residual=residual,
                    message="Faction population did not reconcile after owner reclassification.",
                )
            )
    return violations


def _check_territory(
    auditor: Any,
    world: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
    transitions: Sequence[OwnershipTransition],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    valid_owners = {UNOWNED, *(str(name) for name in world.factions)}
    for region, owner in sorted(closing.owners.items()):
        if owner not in valid_owners:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="territory-partition",
                    account=f"region:{region}:owner",
                    faction=owner,
                    region=region,
                    opening=opening.owners.get(region),
                    closing=owner,
                    residual="unknown_owner",
                    message="Region owner is neither UNOWNED nor a current faction ID.",
                )
            )

    transitions_by_region: dict[str, list[OwnershipTransition]] = defaultdict(list)
    for transition in transitions:
        transitions_by_region[transition.region].append(transition)
    for region in sorted(set(opening.owners) | set(closing.owners)):
        expected_owner = opening.owners.get(region, UNOWNED)
        chain = transitions_by_region.get(region, [])
        chain_valid = True
        for transition in chain:
            if transition.previous_owner != expected_owner:
                chain_valid = False
            expected_owner = transition.new_owner
        if not chain_valid or expected_owner != closing.owners.get(region, UNOWNED):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="territory-partition",
                    account=f"region:{region}:transition-chain",
                    faction=closing.owners.get(region, WORLD),
                    region=region,
                    opening=opening.owners.get(region, UNOWNED),
                    postings=[transition.to_dict() for transition in chain],
                    closing=closing.owners.get(region, UNOWNED),
                    residual="broken_chain",
                    message="Owner boundary states are not explained by the recorded transition chain.",
                )
            )

    territory_postings = [p for p in postings if p.invariant_id == "territory-partition"]
    transitions_by_id: dict[str, list[OwnershipTransition]] = defaultdict(list)
    for transition in transitions:
        transitions_by_id[transition.transaction_id].append(transition)
    territory_postings_by_id: dict[str, list[AuditPosting]] = defaultdict(list)
    for posting in territory_postings:
        territory_postings_by_id[str(posting.transaction_id)].append(posting)
    for transaction_id in sorted(set(transitions_by_id) | set(territory_postings_by_id)):
        transaction_rows = transitions_by_id.get(transaction_id, [])
        transition = transaction_rows[0] if len(transaction_rows) == 1 else None
        group = territory_postings_by_id.get(transaction_id, [])
        valid = (
            transition is not None
            and transition.previous_owner != transition.new_owner
            and transition.cause == "ownership-transfer"
            and len(group) == 2
            and any(
                posting.account == transition.previous_owner
                and posting.delta == -1
                and posting.faction == transition.previous_owner
                and posting.counterpart == transition.new_owner
                and posting.region == transition.region
                and posting.cause == transition.cause
                for posting in group
            )
            and any(
                posting.account == transition.new_owner
                and posting.delta == 1
                and posting.faction == transition.new_owner
                and posting.counterpart == transition.previous_owner
                and posting.region == transition.region
                and posting.cause == transition.cause
                for posting in group
            )
        )
        if not valid:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="territory-partition",
                    account=f"territory-transfer:{transaction_id}",
                    faction=(transition.new_owner if transition else WORLD),
                    region=(transition.region if transition else None),
                    phase=(transition.phase if transition else (group[0].phase if group else "turn")),
                    postings=[posting.to_dict() for posting in group],
                    closing=[row.to_dict() for row in transaction_rows],
                    residual=sum(posting.delta for posting in group),
                    message="Ownership transaction lacks one exact reciprocal region debit and credit.",
                    transaction_id=(None if transaction_id == "None" else transaction_id),
                )
            )
    opening_counts = Counter(opening.owners.values())
    closing_counts = Counter(closing.owners.values())
    posting_counts = Counter()
    for posting in territory_postings:
        posting_counts[posting.account] += posting.delta
    for faction in sorted(set(opening_counts) | set(closing_counts) | set(posting_counts)):
        expected = opening_counts[faction] + posting_counts[faction]
        residual = closing_counts[faction] - expected
        if residual:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="territory-partition",
                    account=f"faction:{faction}:territory",
                    faction=faction,
                    opening=opening_counts[faction],
                    postings=posting_counts[faction],
                    closing=closing_counts[faction],
                    residual=residual,
                    message="Faction territory count did not reconcile with paired transitions.",
                )
            )
    if len(closing.owners) != len(auditor._initial_region_names or ()):
        violations.append(
            _violation(
                auditor,
                turn=opening.turn,
                invariant_id="territory-partition",
                account="world:territory_count",
                opening=len(auditor._initial_region_names or ()),
                closing=len(closing.owners),
                residual=len(closing.owners) - len(auditor._initial_region_names or ()),
                message="Total territory units changed after turn zero.",
            )
        )
    return violations


def _check_endowments(auditor: Any, world: Any, turn: int) -> list[InvariantViolation]:
    current = _snapshot_endowments(world)
    baseline = auditor._initial_endowments or {}
    violations: list[InvariantViolation] = []
    for region in sorted(set(baseline) | set(current)):
        if baseline.get(region) != current.get(region):
            violations.append(
                _violation(
                    auditor,
                    turn=turn,
                    invariant_id="resource-endowment-integrity",
                    account=f"region:{region}:endowments",
                    faction=owner_account(world.regions[region].owner) if region in world.regions else WORLD,
                    region=region,
                    opening=baseline.get(region),
                    closing=current.get(region),
                    residual="changed",
                    message="Frozen resource endowment or suitability mapping changed.",
                )
            )
    return violations


def _check_established(
    auditor: Any,
    world: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    established_postings = [p for p in postings if p.invariant_id == "resource-endowment-integrity"]
    for posting in established_postings:
        if posting.cause not in ESTABLISHED_RESOURCE_CAUSES:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="resource-endowment-integrity",
                    account=f"invalid-cause:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    commodity=posting.commodity,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Established-resource posting used undeclared cause {posting.cause!r}.",
                )
            )
        elif _posting_has_wrong_sign(
            posting,
            positive_causes=CAUSE_SIGN_RULES["resource-endowment-integrity"]["positive"],
            negative_causes=CAUSE_SIGN_RULES["resource-endowment-integrity"]["negative"],
        ):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="resource-endowment-integrity",
                    account=f"invalid-sign:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    commodity=posting.commodity,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Established-resource cause {posting.cause!r} has the wrong sign.",
                )
            )
    keys = set(opening.established) | set(closing.established)
    for region, commodity in sorted(keys):
        account = f"region:{region}:established:{commodity}"
        before = opening.established.get((region, commodity), 0)
        after = closing.established.get((region, commodity), 0)
        delta = _posting_sum(established_postings, invariant_id="resource-endowment-integrity", account=account)
        residual = after - (before + delta)
        if residual:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="resource-endowment-integrity",
                    account=account,
                    faction=closing.owners.get(region, WORLD),
                    region=region,
                    commodity=commodity,
                    opening=before,
                    postings=_posting_details(established_postings, invariant_id="resource-endowment-integrity", account=account),
                    closing=after,
                    residual=residual,
                    message="Established-resource delta lacks an equal declared-cause posting.",
                )
            )
        suitability = 0
        if region in world.regions:
            suitability = to_milliunits(world.regions[region].resource_suitability.get(commodity, 0.0))
        if after < 0 or after > suitability:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="resource-endowment-integrity",
                    account=f"{account}:bounds",
                    faction=closing.owners.get(region, WORLD),
                    region=region,
                    commodity=commodity,
                    opening=0,
                    closing=after,
                    residual={"below_zero": after < 0, "above_suitability": after > suitability},
                    message="Established resource is outside [0, suitability].",
                )
            )
    return violations


def _check_food(
    auditor: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    food_postings = [p for p in postings if p.invariant_id == "local-food-ledger"]
    for posting in food_postings:
        if posting.cause not in FOOD_CAUSES:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="local-food-ledger",
                    account=f"invalid-cause:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    commodity="food",
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Food posting used undeclared cause {posting.cause!r}.",
                )
            )
        elif _posting_has_wrong_sign(
            posting,
            positive_causes=CAUSE_SIGN_RULES["local-food-ledger"]["positive"],
            negative_causes=CAUSE_SIGN_RULES["local-food-ledger"]["negative"],
        ):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="local-food-ledger",
                    account=f"invalid-sign:{posting.account}",
                    faction=posting.faction,
                    region=posting.region,
                    commodity="food",
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Food cause {posting.cause!r} has the wrong sign.",
                )
            )
    for region in sorted(set(opening.food) | set(closing.food)):
        account = f"region:{region}:food"
        before = opening.food.get(region, 0)
        after = closing.food.get(region, 0)
        delta = _posting_sum(food_postings, invariant_id="local-food-ledger", account=account)
        residual = after - (before + delta)
        if after < 0 or residual:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="local-food-ledger",
                    account=account,
                    faction=closing.owners.get(region, opening.owners.get(region, WORLD)),
                    region=region,
                    commodity="food",
                    opening=before,
                    postings=_posting_details(food_postings, invariant_id="local-food-ledger", account=account),
                    closing=after,
                    residual=residual if residual else after,
                    message=(
                        "Regional food changed without an equal closed-vocabulary posting."
                        if residual
                        else "Regional food must be nonnegative."
                    ),
                )
            )
    return violations


def _check_stockpiles(
    auditor: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    stock_postings = [p for p in postings if p.invariant_id == "faction-stockpile-ledger"]
    for posting in stock_postings:
        if posting.cause not in STOCKPILE_CAUSES:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="faction-stockpile-ledger",
                    account=f"invalid-cause:{posting.account}",
                    faction=posting.faction,
                    commodity=posting.commodity,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Stockpile posting used undeclared cause {posting.cause!r}.",
                )
            )
        elif _posting_has_wrong_sign(
            posting,
            positive_causes=CAUSE_SIGN_RULES["faction-stockpile-ledger"]["positive"],
            negative_causes=CAUSE_SIGN_RULES["faction-stockpile-ledger"]["negative"],
        ):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="faction-stockpile-ledger",
                    account=f"invalid-sign:{posting.account}",
                    faction=posting.faction,
                    commodity=posting.commodity,
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Stockpile cause {posting.cause!r} has the wrong sign.",
                )
            )

    for kind, before_map, after_map in (
        ("raw", opening.raw_stockpiles, closing.raw_stockpiles),
        ("produced", opening.produced_stockpiles, closing.produced_stockpiles),
    ):
        for faction, commodity in sorted(set(before_map) | set(after_map)):
            account = f"faction:{faction}:{kind}:{commodity}"
            before = before_map.get((faction, commodity), 0)
            after = after_map.get((faction, commodity), 0)
            delta = _posting_sum(stock_postings, invariant_id="faction-stockpile-ledger", account=account)
            residual = after - (before + delta)
            if after < 0 or residual:
                violations.append(
                    _violation(
                        auditor,
                        turn=opening.turn,
                        invariant_id="faction-stockpile-ledger",
                        account=account,
                        faction=faction,
                        commodity=commodity,
                        opening=before,
                        postings=_posting_details(stock_postings, invariant_id="faction-stockpile-ledger", account=account),
                        closing=after,
                        residual=residual if residual else after,
                        message=(
                            "Stockpile changed without an equal closed-vocabulary posting."
                            if residual
                            else "Stockpile quantity must be nonnegative."
                        ),
                    )
                )
    return violations


def _check_trade(
    auditor: Any,
    turn: int,
    postings: Sequence[AuditPosting],
    transactions: Sequence[TradeTransaction],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    trade_postings = [p for p in postings if p.invariant_id == "trade-pairing"]
    postings_by_transaction: dict[str, list[AuditPosting]] = defaultdict(list)
    for posting in trade_postings:
        postings_by_transaction[str(posting.transaction_id)].append(posting)
    declared = {transaction.transaction_id: transaction for transaction in transactions}
    transaction_ids = set(declared) | set(postings_by_transaction)
    for transaction_id in sorted(transaction_ids):
        transaction = declared.get(transaction_id)
        group = postings_by_transaction.get(transaction_id, [])
        export_rows = [p for p in group if p.cause == "export"]
        import_rows = [p for p in group if p.cause == "import"]
        valid = (
            transaction is not None
            and transaction.quantity_milliunits > 0
            and len(export_rows) == 1
            and len(import_rows) == 1
            and export_rows[0].delta == -transaction.quantity_milliunits
            and import_rows[0].delta == transaction.quantity_milliunits
            and export_rows[0].faction == transaction.exporter
            and import_rows[0].faction == transaction.importer
            and transaction.exporter != transaction.importer
            and export_rows[0].account
            == f"faction:{transaction.exporter}:exports:{transaction.commodity}"
            and import_rows[0].account
            == f"faction:{transaction.importer}:imports:{transaction.commodity}"
            and export_rows[0].counterpart == transaction.importer
            and import_rows[0].counterpart == transaction.exporter
            and export_rows[0].commodity == transaction.commodity
            and import_rows[0].commodity == transaction.commodity
            and sum(posting.delta for posting in group) == 0
        )
        if not valid:
            commodity = transaction.commodity if transaction else (group[0].commodity if group else None)
            violations.append(
                _violation(
                    auditor,
                    turn=turn,
                    invariant_id="trade-pairing",
                    account=f"trade:{transaction_id}",
                    faction=(
                        transaction.exporter
                        if transaction is not None
                        else _transaction_source_faction(group)
                    ),
                    commodity=commodity,
                    phase=transaction.phase if transaction else (group[0].phase if group else "turn"),
                    postings=[posting.to_dict() for posting in group],
                    closing=transaction.to_dict() if transaction else None,
                    residual=sum(posting.delta for posting in group),
                    message="Trade transaction lacks one exact matching export and import.",
                    transaction_id=transaction_id,
                )
            )
    return violations


def _check_treasuries(
    auditor: Any,
    opening: TurnSnapshot,
    closing: TurnSnapshot,
    postings: Sequence[AuditPosting],
) -> list[InvariantViolation]:
    violations: list[InvariantViolation] = []
    treasury_postings = [posting for posting in postings if posting.invariant_id == "treasury-ledger"]
    for posting in treasury_postings:
        if posting.cause not in TREASURY_CAUSES:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="treasury-ledger",
                    account=f"invalid-cause:{posting.account}",
                    faction=posting.faction,
                    commodity="currency",
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Treasury posting used undeclared cause {posting.cause!r}.",
                    transaction_id=posting.transaction_id,
                )
            )
        elif _posting_has_wrong_sign(
            posting,
            positive_causes=CAUSE_SIGN_RULES["treasury-ledger"]["positive"],
            negative_causes=CAUSE_SIGN_RULES["treasury-ledger"]["negative"],
        ):
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="treasury-ledger",
                    account=f"invalid-sign:{posting.account}",
                    faction=posting.faction,
                    commodity="currency",
                    phase=posting.phase,
                    postings=[posting.to_dict()],
                    residual=posting.delta,
                    message=f"Treasury cause {posting.cause!r} has the wrong sign.",
                    transaction_id=posting.transaction_id,
                )
            )

    accounts = set(opening.treasuries) | set(closing.treasuries)
    for account in sorted(accounts):
        before = opening.treasuries.get(account, 0)
        after = closing.treasuries.get(account, 0)
        delta = _posting_sum(treasury_postings, invariant_id="treasury-ledger", account=account)
        residual = after - (before + delta)
        account_postings = _posting_details(
            treasury_postings,
            invariant_id="treasury-ledger",
            account=account,
        )
        faction = account_postings[-1]["faction"] if account_postings else _faction_from_treasury_account(account)
        if residual:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="treasury-ledger",
                    account=account,
                    faction=faction,
                    commodity="currency",
                    opening=before,
                    postings=account_postings,
                    closing=after,
                    residual=residual,
                    message="Treasury changed without an equal closed-vocabulary posting.",
                )
            )

    transfer_groups: dict[str, list[AuditPosting]] = defaultdict(list)
    for posting in treasury_postings:
        if posting.cause == "treasury-transfer":
            transfer_groups[str(posting.transaction_id)].append(posting)
    for transaction_id, group in sorted(transfer_groups.items()):
        valid = (
            transaction_id != "None"
            and len(group) == 2
            and sum(posting.delta for posting in group) == 0
            and {1 if posting.delta > 0 else -1 if posting.delta < 0 else 0 for posting in group} == {-1, 1}
            and group[0].account != group[1].account
            and group[0].counterpart == group[1].account
            and group[1].counterpart == group[0].account
        )
        if not valid:
            violations.append(
                _violation(
                    auditor,
                    turn=opening.turn,
                    invariant_id="treasury-ledger",
                    account=f"treasury-transfer:{transaction_id}",
                    faction=_transaction_source_faction(group),
                    commodity="currency",
                    postings=[posting.to_dict() for posting in group],
                    residual=sum(posting.delta for posting in group),
                    message="Treasury transfer does not contain one exact paired debit and credit.",
                    transaction_id=None if transaction_id == "None" else transaction_id,
                )
            )
    return violations


def _faction_from_treasury_account(account: str) -> str:
    parts = account.split(":")
    if len(parts) >= 3 and parts[0] == "faction":
        return parts[1]
    return WORLD
