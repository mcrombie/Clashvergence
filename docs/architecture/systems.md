# Simulation scope

## What It Simulates

Each run creates a world containing regions and factions. Regions track ownership, resource endowments, output, trade route state, food storage, population, terrain, climate, ethnic and religious composition, technology presence and adoption, integration, settlement level, administrative state, shock exposure, migration pressure, and unrest. Factions track treasury, identity, doctrine, ethnicity, diplomacy, political structure, resource access, trade income, administrative capacity, religion, succession, institutionalized technologies, elite blocs, military state, shock resilience, and population movement.

The [turn sequence](execution.md) records the exact phase order and the current annual cadence.

## Implemented Systems

- Terrain-aware and climate-aware regions.
- Multiple hand-authored and generated map layouts.
- Faction naming, identity, language, government forms, and polity tiers.
- Doctrine profiles that adapt from homeland, climate, terrain, and lived experience.
- Annual year-turn cadence with climate-weighted dominant-season variation.
- Expansion, attack, and development decision logic, with terrain/climate personality, bloc competition, and dual-track action selection shaping strategy.
- Specific resources including grain, livestock, horses, wild food, timber, copper, stone, salt, and textiles.
- Resource production, shortages, domesticable resource spread, extraction sites, roads, storehouses, markets, irrigation, pastures, logging camps, mines, and quarries.
- Internal trade routing, route bottlenecks, sea and river links, foreign trade, trade income, import reliance, trade warfare, and blockade losses.
- Annual food production, consumption, storage, spoilage, shortages, and salt preservation effects.
- Population growth, population transfer, migration, refugees, frontier settlement, and climate/terrain-shaped migration pressure.
- Homeland, core, and frontier integration.
- Ethnicity, ethnic claims, language contact, and same-people regime tension.
- Unrest, crises, secession, restoration, rebel proto-states, and rebel independence.
- Diplomacy including rivalry, pacts, alliances, truces, tributary relationships, war objectives, peace terms, and diplomatic breakdown.
- Administrative capacity, administrative reach, tax capture, autonomy, overextension, and administrative maintenance pressure.
- Military institutions including manpower, standing forces, readiness, logistics, fortifications, garrisons, naval bases, battle losses, and reform pressure.
- Religion, sacred sites, religious legitimacy, religious unrest, conversion pressure, clergy support, tolerance, zeal, and reform pressure.
- Dynastic succession, rulers, heirs, regencies, legitimacy, prestige, claimant pressure, and succession crises.
- Elite blocs and internal political pressure.
- Emergent political ideologies, including legalism, civic republicanism, sacred kingship, merchant constitutionalism, imperial universalism, reform movements, military frontierism, lineage traditionalism, and anti-tax provincialism, derived from institutions and social blocs.
- Practical technology diffusion through regional exposure, local adoption, and faction institutionalization.
- Seafaring-gated maritime contact, expansion, attack reach, naval power, and sea-link visibility.
- Urban specialization, capital selection, and urban network value.
- Long-cycle shocks including climate anomalies, famine, epidemic disease, soil exhaustion, ecological degradation, resource depletion, trade collapse, population loss, and recovery.
- Event logs, chronicles, metrics snapshots, balance dashboards, pressure diagnostics, dead-system observation, and an HTML turn-by-turn viewer.
- Optional AI-assisted interpretive narrative generation.

## Prototype limitations

- Clashvergence is not a full player-facing game yet. The current `--game`
  and `--game-server` modes are proof-of-concept interfaces for
  limited-visibility turn control with resumable local saves.
- The simulation is not tuned for faction symmetry, fairness, or short-term fun.
- Output can be noisy, especially in long runs with many events.
- The HTML viewer can become very large for long simulations.
- Production chains are still shallow relative to the resource/trade framework.
- Technology is a V1 practical-method diffusion layer, not a deep transformational history model.
- Ideology is an early emergent layer. It now feeds back into administration, unrest, diplomacy, trade, integration, and military projection, but it is still intentionally broad rather than a detailed intellectual-history model.
- Urban specialization exists, but deeper city networks and labor/craft roles remain future work.
- Long-cycle shocks are implemented, but their event volume and pressure effects still need calibration.
- Internal politics exists through succession, religion, claimants, ideology, and elite blocs, but still needs stronger calibration around diplomacy, revolt, and state capacity.
