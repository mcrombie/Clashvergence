# Prototype priorities

Historical release context from the earlier README. Consult the [roadmap](../ROADMAP.md) for planning.

## Release Status

Current target release:

```text
v0.9.0 - Historical Simulation Prototype
```

This milestone is intended as a substantial public prototype, not a stable v1.0 release. The simulation is usable, inspectable, and capable of generating rich turn-by-turn histories, but systems are still being tuned and several mechanics remain intentionally experimental.

## Development Philosophy

This project should move faster than a typical productized game, but not so fast that the simulation becomes unreadable or internally inconsistent.

The useful test philosophy here is:

- keep strong invariant tests
- keep a few seeded smoke runs
- use experiment scripts for observation
- avoid heavy regression gates for every new feature

That fits a simulation where the interesting question is often, "what does this system do when combined with the others?" rather than, "is this perfectly balanced for players?"

## Recommended Near-Term Focus

The next major priorities after v0.9.0 are:

1. Use pressure diagnostics around runaway formation, late-war cadence, shock volume, action incentives, and pressure propagation to identify targeted tuning patches.
2. Tune pressure and action mix from repeated-run evidence so terrain, climate, resources, trade, state capacity, legitimacy, and internal blocs produce distinct strategies without flattening faction personality.
3. Calibrate annual-turn shocks so they create legible long-cycle stress without overwhelming reports.
4. Deepen production chains, strategic resources, and trade dependencies now that the first resource/trade layer exists.
5. Deepen state capacity, legitimacy, religion, migration, succession, and elite politics so they create more visible causal pressure.
6. Observe and tune technology diffusion so trade, density, stability, resources, and institutions create visible divergence without becoming a game-like tech tree.
7. Grow the game-facing layer carefully: keep human controls on the same legal
   action API as AI factions, preserve limited visibility, then deepen save/load,
   diplomacy controls, richer affordances, and stronger browser inspection tools.

More detailed sequencing and rationale live in [ROADMAP.md](../ROADMAP.md).
