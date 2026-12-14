# World state and outputs

[WorldState](../../src/core/models.py) is the mutable simulation model. [RunSession](../../src/gameplay/session_types.py) adds run settings, a directory and the snapshot count. State used for playback, visibility or reporting is a projection of the simulation.

## Persistence

| Artifact | Producer and consumer |
| --- | --- |
| `config.json` | RunConfig fields used by the session loader to restore mode, map, seed and player identity |
| `world_state.json` | Full [serialized world](../../src/persistence/world_serialization.py), including random state when saved. Loading restores the tuple structure required by Python's generator |
| `snapshots.jsonl` | One player or observer view per recorded snapshot, with a snapshot index and mode |
| `current_snapshot.json` | Most recent snapshot record. The loader can also count JSONL rows to recover the index |
| `events.jsonl` | Newly observed events appended in world order |
| `simulation_view.html` | Playback data, controls and styles embedded in one document |
| `sim_world.json` | Separate [web export](../../export_sim_world.py) produced from the saved world |

A fresh interactive session initializes a snapshot stream. Resume reads the existing files and appends subsequent turns. A batch with `--run-dir` saves the terminal world and configuration without replaying all snapshots to JSONL. Headless advance loads the same world and writes a new snapshot. Snapshot numbers include an initial view when recorded, so they can differ from simulation turn numbers.

The simulation uses Python's process-global random state. Changing seed timing, iteration order or the point at which saves capture the generator can change a resumed world. The public demo isolates session state separately and retains it in memory.

## Views and browser assets

- [Player state](../../src/gameplay/player_view.py) applies faction knowledge. [Observer state](../../src/gameplay/observer_view.py) summarizes the whole world. [World Builder](../../src/api/world_builder_view.py) adapts those views to the map client.
- [Simulation playback](../../src/visualization/simulation_viewer/view_model.py) joins recorded snapshots, event descriptions, standings and map geometry. The page reads embedded data and can be opened from disk.
- [Local game](../../src/api/game_server.py) serves the assembled client and JSON endpoints. The [public demo](../guides/demo_api.md) uses separate routes and a bounded in-memory store.
- [Template assembly](../../src/visualization/assets.py) reads each page's `template.html` beside its CSS and JavaScript. Slots are replaced once, keeping map labels and JSON literal. The templates declare script order. Edit source files under `src/visualization/` and regenerate pages. No JavaScript build step is required.
- [Live lore](../../src/reporting/live_lore.py) writes a reader and a companion JSON file. [The alternate viewer](../../src/visualization/alternate_viewer.py) has its own template and playback logic.

## Evaluation and external calls

Offline evaluation uses [contract workloads](../../src/evaluation/workloads.py) with provider naming disabled. Determinism workers compare the same report builders used by batch mode. Conservation checks instrument domain changes and reconcile independent snapshots. Keep the versioned contract, scenario files and prompts separate from generated reports. See [evaluation](../guides/evaluation.md) for run requirements.
