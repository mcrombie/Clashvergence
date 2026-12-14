# Run modes and saves

Start in the repository root. The examples assume that `python` selects Python 3.14. On Windows, `py -3.14` also works.

~~~powershell
py -3.14 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:CLASHVERGENCE_ENABLE_AI_FACTION_NAMING = "0"
$env:CLASHVERGENCE_ENABLE_AI_INTERPRETATION = "0"
~~~

The two settings override values read from `.env.local`. Keep both off for offline work and avoid commands that explicitly request generation. The optional packages are listed in `requirements-optional.txt`. The demo container uses `requirements-demo.txt`.

## Batch and continuation

~~~powershell
python main.py --map thirty_seven_region_ring --turns 20 --num-factions 4 --seed release-smoke --ai-narrative off --run-dir reports/runs/example
python main.py --headless-advance --run-dir reports/runs/example --ai-narrative off
python export_sim_world.py reports/runs/example/world_state.json reports/runs/example/sim_world.json
~~~

The first command writes the shared reports under `reports/` and a resumable world, configuration and viewer under `reports/runs/example/`. Add `--live-lore` for a reader page and JSON refreshed after each turn. Long histories can create very large pages. The second command advances the saved world by exactly one turn and rewrites the viewer in the run directory. The export command produces a separate representation for the external map viewer.

Choose a fresh directory for every new run. Back up any valuable save before resuming it. The interactive launch path clears previous snapshot and event files when starting a new session there.

## Map sources

~~~powershell
python main.py --map-lab
python main.py --map generated --map-regions 24 --turns 4 --num-factions 4 --seed cv-seed --ai-narrative off
python main.py --map-file experiments/azhora_scenario4.cmap.json --turns 2 --seed scenario-check --ai-narrative off --run-dir reports/runs/scenario
~~~

The lab writes `reports/map_generator.html`, a standalone preview and command builder. A supplied scenario overrides the map and faction count. File-backed definitions live in a process-local registry. Use the same `--map-file` on a later headless invocation that needs to render that map.

## Interactive play

~~~powershell
python main.py --game --map thirteen_region_ring --turns 2 --seed game-demo --run-dir reports/runs/game-demo
python main.py --game --resume --run-dir reports/runs/game-demo --turns 1
python main.py --game-server --resume --run-dir reports/runs/game-demo
~~~

Choose an action from the current list, or enter `skip`. Without `--player-faction` a new game chooses the first generated faction. Resume keeps the saved faction. The browser server defaults to `http://127.0.0.1:8765/`. Use `--observer-server` for a new autonomous run.

The local API serves the current view at `GET /api/state`. Submit a visible action ID such as `{"action_id":"skip"}` to `POST /api/action`. Player views limit information about other factions. The local server also supports observer, perspective and save operations. Keep it local. The [demo API](demo_api.md) uses a different protocol and temporary storage.

## Optional provider calls

Batch mode always prepares a structured summary for inspection. Automatic prose depends on the interpretation flag and a key. Explicit `--ai-narrative on` requests generation even if the environment default is off. Naming is controlled independently. Both features can incur costs. Set credentials in the environment or an ignored local file only.

Style retrieval with `--ai-narrative-rag` uses texts in `corpus/` or `--ai-narrative-corpus-dir`. The corpus fetcher accesses external sources. Indexing and retrieval can use provider embeddings when credentials are present. The one-shot `generate_narrative.py` and `run_azhora_sc4.bat` are outside the offline checks.

## Automation

When a file-backed map is missing from the registry, headless advance can save a turn and then fail to render the viewer. Check the saved turn before retrying to avoid advancing twice.

The daily Azhora workflow expects `reports/runs/azhora_sc4_live/config.json` and `world_state.json` in the checkout. These files are ignored and absent from a fresh checkout. It also attempts to commit and push the updated state. Treat provisioning, map registration and publication as separate operational work.
