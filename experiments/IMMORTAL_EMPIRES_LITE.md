# Immortal Empires Lite

Immortal Empires Lite is a fan-authored, offline campaign proxy for running Total War-style experiments in Clashvergence. It does not launch Total War: WARHAMMER III and does not reproduce Creative Assembly's campaign or battle engine.

The initial scenario contains:

- 58 regions across five land components, joined by 15 sea routes and 10 river routes
- 10 starting factions plus the delayed Ruinous Host
- aggregate manpower, standing forces, readiness, quality, logistics, and force projection
- asymmetric faction governments, treasuries, military traditions, technologies, religions, and starting infrastructure
- authored alliances, pacts, and rivalries
- a deterministic, population-conserving corruption proxy
- a turn-60 endgame arrival and scheduled shocks at turns 30, 75, and 100

## Run it

From the repository root:

```powershell
python experiments\experiment_immortal_empires_lite.py `
  --conditions full no_corruption no_crisis plain `
  --turns 120 `
  --runs 10 `
  --seed-prefix ie-lite
```

The default outputs are:

- `reports/immortal_empires_lite_report.txt`
- `reports/immortal_empires_lite_report.json`

Add `--viewer-output reports/immortal_empires_lite.html` to export the first run to the standard HTML viewer.

For a quick crisis smoke test, use 61 turns. Clashvergence's internal turns start at zero, so the event recorded at turn 60 is processed by the 61st `run_turn` call:

```powershell
python experiments\experiment_immortal_empires_lite.py `
  --conditions full no_crisis `
  --turns 61 `
  --runs 1
```

## Conditions

| Condition | Corruption proxy | Crisis arrival and scheduled shocks |
| --- | --- | --- |
| `full` | On | On |
| `no_corruption` | Off | On |
| `no_crisis` | On | Off |
| `plain` | Off | Off |

Every condition uses the same map-registration key and the same resolved seed for a paired opening state. The JSON report retains every run, condition summaries, and per-seed deltas from `full`. Once a treatment changes the world, later random choices can naturally diverge; this is paired stochastic simulation, not lockstep replay.

## What to measure

The runner reports faction survival and territory, effective faction count, regional churn, attacks and success rate, corruption coverage, aggregate force concentration, diplomacy events, crisis arrival and territory, and runaway/comeback indicators. Raw per-faction results include population, treasury, standing forces, manpower, army quality, readiness, and force projection.

The corruption mechanic is deliberately explicit: named corrupt religions spread to adjacent land regions at the authored rate while conserving each region's population. It is a strategic-pressure proxy, not an implementation of WARHAMMER III corruption rules. Armies are likewise faction-level aggregates; claims about unit rosters, spell use, battlefield pathfinding, or exact autoresolve outcomes are outside this version's scope.

## Edit the experiment

- `immortal_empires_lite.cmap.json` controls geography, ownership, routes, faction labels and traits, technologies, and the delayed arrival.
- `immortal_empires_lite.scenario.json` controls faction profiles, diplomacy, corruption seeds and spread, shocks, and treatment toggles.
- `experiment_immortal_empires_lite.py` validates inputs, constructs each paired world, runs the treatments, and writes reports.

Keep scenario changes versioned with the resulting JSON report so conclusions remain tied to a specific parameter set.
