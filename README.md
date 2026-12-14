# Clashvergence

Clashvergence simulates how societies grow, compete and fragment. Each run produces an inspectable history of regions and factions, including migration, trade, political change and environmental shocks. The prototype favors historical simulation over competitive balance. One turn currently represents one year.

[Watch Orrava live](https://www.mcrombie.com/projects/orrava) as seventeen bands explore six continents. The [hourly publisher](docs/guides/orrava.md) advances the same world for all visitors.

## Run a history

Use Python 3.14 from the repository root. The core simulation uses the standard library. In PowerShell, these settings keep both optional provider features off, including when local credentials are present.

~~~powershell
$env:CLASHVERGENCE_ENABLE_AI_FACTION_NAMING = "0"
$env:CLASHVERGENCE_ENABLE_AI_INTERPRETATION = "0"
python main.py --map thirty_seven_region_ring --turns 20 --num-factions 4 --seed release-smoke --ai-narrative off
~~~

Open `reports/simulation_view.html` after the run. The same directory contains `results.txt`, `chronicle.txt` and `interpretive_narrative_input.json`. A new batch overwrites the shared reports. Use a separate `--run-dir` for each world you want to continue.

## Choose a mode

| Goal | Command |
| --- | --- |
| Inspect all options | `python main.py --help` |
| Preview map settings | `python main.py --map-lab` |
| Play in the terminal | `python main.py --game --map thirteen_region_ring --turns 2 --seed game-demo --run-dir reports/runs/game-demo` |
| Resume that game in a browser | `python main.py --game-server --resume --run-dir reports/runs/game-demo` |
| Watch autonomous factions locally | `python main.py --observer-server --map thirteen_region_ring --seed observer-demo` |
| Run the temporary public-demo API locally | `python -m src.api.demo_server` |

## Verify a checkout

Install pytest in your development environment, then run the tests and validate the frozen evaluation contract.

~~~powershell
python -m pip install pytest
python -m pytest
python scripts/run_evaluation.py validate
~~~

Contract validation checks the specification. The [evaluation guide](docs/guides/evaluation.md) covers running the individual suites and their provenance requirements.

## Find your way around

- [Run modes and saves](docs/guides/running.md) covers scenarios, generated maps, snapshots and offline operation.
- [Project structure and task map](docs/architecture/project_structure.md) identifies where changes belong.
- [Execution paths](docs/architecture/execution.md) traces a batch, a full turn and a player development action.
- [World and outputs](docs/architecture/world_state.md) describes state, persistence, visibility and browser resources.
- [Demo API](docs/guides/demo_api.md) describes the separate in-memory service and the Docker entry point.
- [Documentation index](docs/README.md) separates current guides from designs, release notes and implementation history.
