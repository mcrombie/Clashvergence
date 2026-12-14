# Tests, experiments and evaluation

Run commands from the repository root with both optional AI flags off for offline checks. See [run settings](running.md).

## Running Tests

Use `python -m pytest`, since `pytest` may not be on `PATH` in every shell:

```powershell
python -m pytest
```

Current tests are most valuable when they protect simulation coherence:

- invalid state transitions
- broken event serialization
- diplomacy and doctrine regressions
- metric/reporting failures
- crash-level failures in core turn processing

## Evaluation harness

The frozen, mechanics-only evaluation contract is documented in
[`EVAL_CONTRACT.md`](../../EVAL_CONTRACT.md) and stored in
[`evaluation/contract-v1.json`](../../evaluation/contract-v1.json). Validate it from
the project root with:

```powershell
python scripts/run_evaluation.py validate
```

A committed, clean working tree and a contract byte-identical to the producing
commit are required for a run of record. The four
declared suites are launched separately so their denominators and process
boundaries remain visible:

```powershell
python scripts/run_evaluation.py determinism
python scripts/run_evaluation.py conservation
python scripts/run_evaluation.py performance
python scripts/run_evaluation.py narrative --conservation-run reports/evaluation/<conservation-run-id> --model <exact-model-id>
```

During harness development, add `--allow-dirty-diagnostic` after the suite name
to retain a permanently labeled diagnostic result. Every invocation creates a
new append-only directory under `reports/evaluation`; failures are sealed into
that directory instead of being retried or replaced.

The checked-in narrative pricing manifest is intentionally unset and the
contract has live execution disabled, so the narrative command blocks before
provider access until the owner freezes exact model prices and spend
authorization in a committed pricing manifest and contract revision. Live
billing is restricted to runs of record. The harness never scores a
history or narrative. Seed sensitivity, calibration to authored history, and
narrative-quality judgment are explicitly outside contract v1.

For the established-capacity ledger, the JSON equation includes growth, diffusion, development and decay. The explanatory text in the original contract guide also mentions quantization. Follow the JSON for this ledger.

## Running Experiments

The experiment scripts are observation tools. They are useful for spotting pathological behavior, runaway collapse, underused systems, and dead systems. They are not meant to force symmetric game balance.

The balance dashboard includes pressure diagnostics for runaway context, late-war cadence, shock volume, pressure propagation, and dashboard-only action utility samples.

Example balance dashboard run:

```powershell
python experiments/experiment_balance_dashboard.py --maps thirty_seven_region_ring --turns 20 --runs 10 --num-factions 4
```

For annual-turn calibration, compare multiple horizons:

```powershell
python experiments/experiment_balance_dashboard.py --maps thirty_seven_region_ring --turns 80 150 250 --runs 10 --num-factions 4
```

Example Azhora calibration run:

```powershell
python experiments/experiment_azhora_calibration.py --runs 25 --turns 150
```

The Azhora calibration script translates the current world-builder Azhora map
when available, runs many seeded histories, and writes:

```text
reports/azhora_calibration_report.txt
reports/azhora_calibration_report.json
```

Use it to compare dominant families, contested regions, successor-state rates,
system activity, and seeds worth inspecting in the full viewer.
