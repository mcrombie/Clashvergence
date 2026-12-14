# Where changes belong

Start with [main.py](../../main.py) for the command line or [demo_server.py](../../src/api/demo_server.py) for the standalone demo. Both paths use the same world and turn rules. The ownership of a run, its lifetime and the information presented to users differ.

```text
Clashvergence/
  main.py                  command entry and legacy exports
  src/
    cli/                   mode selection, options and run coordination
    core/                  state definitions, world construction, calendar and turn order
    geography/             maps, imports, generation, climate, terrain and movement
    factions/              identity, doctrine, arrivals and autonomous choices
    actions/               targets, resolution and outstanding projects
    economy/               resource, trade, food and fiscal calculations
    society/               population, culture, settlement, technology and shocks
    politics/              control, government, diplomacy and political transitions
    gameplay/              playable sessions, action validation and visible state
    persistence/           run directories and world serialization
    api/                   local game and public demo HTTP interfaces
    reporting/             history, metrics, chronicle and text output
    narrative/             structured summaries, prompts, retrieval and provider calls
    visualization/         HTML templates, browser scripts, styles and view models
    analysis/              repeated-run comparisons
    evaluation/            contract loading, instrumentation, workers and artifacts
    _compat/               earlier flat Python import paths
  tests/                   behavioral, API, persistence and evaluation tests
  experiments/             scenario inputs and research commands
  evaluation/              versioned contract, schemas and pricing input
  scripts/                 evaluation launcher
  corpus/                  fetcher and optional local source data
  docs/                    current guides, architecture and design proposals
  archive/                 earlier decisions and records
```

## Task map

All source paths in the table are relative to [src/](../../src/).

| Task | Start here | Also inspect |
| --- | --- | --- |
| Add a flag or change mode routing | `cli/arguments.py`, `cli/launcher.py` | The corresponding handler in `cli/` and `tests/test_main.py` |
| Change a world field | `core/models.py`, `core/world.py` | `persistence/world_serialization.py`, projections, history and evaluation |
| Load a map | `geography/maps.py`, `map_files.py`, `map_generator.py` | `world_builder_adapter.py` validates the separate demo input |
| Change turn ordering | `core/simulation.py` | [Turn sequence](execution.md), determinism and conservation tests |
| Change a decision | `factions/action_selection.py` | Target scoring in `actions/` and player options in `gameplay/player_actions.py` |
| Change a project | `actions/development.py`, `expansion.py` or `combat.py` | `actions/projects.py`, deferred completion and `politics/diplomacy.py` |
| Change trade or income | `economy/turn.py`, `trade_routes.py`, `foreign_trade.py` | `distribution.py`, `taxation.py`, `treasury.py` and audit postings |
| Change population or movement | `society/population.py`, `migration.py` | `economy/food.py`, `society/shocks.py` and `politics/integration.py` |
| Change political transitions | `politics/unrest.py`, `rebellion.py`, `succession.py` | `region_control.py`, `dynasties.py`, `society/ethnicity.py` |
| Change what a player sees | `gameplay/visibility.py`, `player_view.py` | `observer_view.py` and `api/world_builder_view.py` produce different projections |
| Change save or resume | `gameplay/session.py`, `persistence/session_files.py` | `gameplay/interactive_driver.py` and `cli/headless_advance.py` |
| Change the demo | `api/demo_server.py`, `demo_sessions.py`, `demo_history.py` | [HTTP contract](../guides/demo_api.md) and demo tests |
| Change a report | `reporting/results_report.py`, `event_formatting.py`, `chronicle.py` | `reporting/metrics.py`, `region_history.py` and `event_analysis.py` |
| Change generated prose | `narrative/narrative_summary.py`, `prompts.py`, `interpretation.py` | `story_seeds.py`, `narrator.py` and `style_retrieval.py` |
| Change the browser | `visualization/simulation_viewer/`, `game_client/` or `map_generator/` | Each template determines which styles and scripts are inlined and in what order |
| Measure a change | `evaluation/cli.py`, `evaluation/workloads.py` | [Evaluation](../guides/evaluation.md), the root `evaluation/` data and `experiments/` |

## Earlier imports

New code imports the owner directly. Python searches `src/_compat/` last for earlier flat paths such as `src.models`, `src.session` and `src.simulation`. A relocated module shares the underlying module object. Where a file became several modules, the old path exports the original functions and types. The `actions`, `factions` and `narrative` packages also preserve their original imports. Keep logic in the owning module and patch dependencies there in tests.

The former `heartland.py` covered society, politics and region history. The former `resource_economy.py` now has an orchestration entry in `economy/turn.py`. Presentation and narrative code consume recorded data. They do not own simulation transitions.
