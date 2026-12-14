# Execution paths

## Starting a run

1. [main.py](../../main.py) exposes the historical Python entry points and calls [the launcher](../../src/cli/launcher.py). [Arguments](../../src/cli/arguments.py) default to `multi_ring_symmetry`, 20 turns and four factions.
2. A supplied `--map-file` first registers a scenario in `MAPS` and replaces the requested map name and faction count. Dispatch then checks map lab, headless advance, observer server, browser game and terminal game, in that order. The remaining path runs a batch.
3. [Batch execution](../../src/cli/batch_run.py) builds map overrides, seeds the generator when requested and calls [create_world](../../src/core/world.py). The world owns the mutable regions, factions, projects, event log and histories. The handler captures starting treasuries and setup details before play.
4. [run_simulation](../../src/core/simulation.py) calls `run_turn` repeatedly. An optional live-lore callback runs after each completed turn. The batch then builds the chronicle, results and structured narrative input. A provider request depends on the narrative settings.
5. [The viewer](../../src/visualization/simulation_viewer/viewer.py) writes a portable HTML page. Supplying `--run-dir` also saves the final world, configuration and a viewer there. The shared report paths stay under `reports/`.

## One turn

The sequence in [core/simulation.py](../../src/core/simulation.py) is observable. Reordering random draws, changing when the next faction sees a mutation or omitting a refresh can change the rest of a seeded history.

| Phase | Effects in execution order |
| --- | --- |
| Start | Apply arrivals, trade pressure and long-cycle shocks. Advance resources, refresh shock totals, administration, military state and visibility. |
| Projects | [Advance commitments](../../src/actions/projects.py), finish due work and free completed tracks before new choices. |
| Factions | Build the active order, optionally shuffle, refresh state for each actor, then resolve supplied actions, diagnostic selections or autonomous choices. Refresh the actor's view and shared state after acting. |
| After actions | Run subfactions, refresh the economy, resolve unrest, apply treasury and food changes, resolve shocks, integration, technology, trade effects and migration. Refresh derived state between dependent operations. |
| Year end | Advance long-term economic changes, religion, succession, population, settlements, urban roles, elites, ideology, rebels, social forms, tiers, civilization cycles and standing orders. The calendar currently has one turn per year. |
| Diplomacy | Refresh administration and military state, update relationships, apply tribute using the fiscal snapshot, then update language contact, doctrine and visibility. |
| Record | Refresh culture roots and record metrics and regional history under the completed turn. Increment `world.turn` before returning to the caller. |

[The resource coordinator](../../src/economy/turn.py) advances growth and depletion when `advance_resources=True` at turn start. Later refreshes recompute routes, access and other values with that flag off. They can still modify state, including storage subject to capacity limits. Preserve the order of audit postings.

## A player selects development

1. [The player view](../../src/gameplay/player_view.py) includes available actions. [player_actions.py](../../src/gameplay/player_actions.py) builds options with stable IDs such as `develop:L` when that target is legal.
2. The terminal and local `POST /api/action` both call [submit_player_action](../../src/gameplay/interactive_driver.py). It normalizes the ID and checks it against the current options. An invalid ID raises `InteractiveActionError` before the session advances.
3. [advance_one_turn](../../src/gameplay/session.py) supplies the selected `ActionOption` only for the player faction and disables turn-order shuffling. In this path a missing choice for another faction falls back to `choose_action`. Autonomous runs without a provider can use `choose_actions` to select multiple actions.
4. The engine dispatches the option through `apply_action_option` to [develop](../../src/actions/development.py). The rule checks the administrative track and current target eligibility, scores the project and reads its duration. An immediate project changes the region and records a `develop` event. A longer project occupies the admin track and emits `project_started`. A later project phase calls `complete_develop_project`.
5. The rest of the turn still runs. [write_snapshot](../../src/persistence/session_files.py) records the correct view, new events and full world. The caller receives a `TurnResult`. The local server builds a response from the updated session and the [browser panels](../../src/visualization/game_client/panels.js) redraw the view.

For file formats and client boundaries see [world state and outputs](world_state.md).
