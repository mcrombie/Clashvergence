# Orrava live

[Watch the shared atlas](https://www.mcrombie.com/projects/orrava) or inspect the [hourly worker](https://github.com/mcrombie/Clashvergence/actions/workflows/orrava.yml). Year 0 is the founding of a new world using the second edition of [Orrava](../../experiments/orrava.cmap.json). The forty-year map trial is separate.

## Clock and publication

Each hourly window starts at 17 minutes past the hour in UTC. The [clock](https://github.com/mcrombie/Clashvergence/actions/workflows/orrava-clock.yml) uses two repository environments with [wait timers](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments#wait-timer). Configure `orrava-start` for one minute and `orrava-hourly` for 59 minutes. Neither stores credentials. GitHub waits before allocating a runner.

After the wait, the clock aligns to the requested UTC slot, queues its successor with that slot's next deadline, and asks the publisher to check the save. A clock run that wakes more than 75 seconds early stops so a missing timer cannot trigger a dispatch loop. A late start can delay the next few checks while the 59-minute timer returns to the minute mark. The clock has permission to dispatch actions only. Only the publishing job can write to the save.

[GitHub schedules can be delayed](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). The original scheduled checks at minutes 17, 37 and 52 serve as backups. These checks and publisher deployments can restart a stopped clock. If an entire window is missed, the publisher resumes with one new year, without simulating a batch of missed turns.

The workflow checks out code from `main` and the save from [orrava-live](https://github.com/mcrombie/Clashvergence/tree/orrava-live). Only a due invocation draws new entropy, seeds the global and world generators, and calls the standard annual turn with randomized faction order. It validates the save by reloading it before publishing. No AI providers are needed.

The clock and the publisher each serialize their own jobs. The worker checks the due time again before simulating. A single fast-forward push updates the checkpoint record, current edition and archive together. If another publisher has moved the branch, the push fails. Retry from a fresh checkout. Never force-push a competing save.

## What readers receive

The website fetches `latest.json` directly from the public data branch and checks the season and normalized map SHA-256. The page polls while visible and requests `years/N.json` only for a year the reader selects. Loading a page cannot trigger a turn. The static map assets contain geography and founding locations.

- `slot`, `published` and `next` are UTC Unix seconds. The publication time is recorded when the edition is prepared for commit.
- Each province has an owner key or null, population and unrest. `previous` stores last year's values only for changed provinces.
- `names` maps faction keys to current names. Event rows contain the event type, province, faction and significance. The events are ordered by significance.
- `engine` identifies the simulation revision. `year` is the number of completed turns.

## Recovery and operations

The current compressed save in the Actions cache is optional. `anchor.xz` stores the full continuing state every 24 completed turns. The worker omits reporting histories and the process PRNG state. `recovery.json` records digests and draws for up to 23 **already published** turns after the anchor. On a cold start the worker reconstructs only these completed turns, checking the SHA-256 of each state. A mismatch stops publication. All branch data is public.

If a turn is late, inspect the workflow runs first. A manual **Run workflow** on `main` uses the same clock and will do nothing early. Check Actions permissions, the latest successful push and the job logs before retrying. The viewer continues to show the last good edition during an outage. To pause publication, disable the publisher and the clock and cancel any waiting clock run. To resume, enable both and run **Orrava clock** on `main` with target `start` once. Confirm its successor is waiting and inspect the independent **Orrava hourly turn** run. The clock does not need a personal access token or a running computer.

Use Python 3.14 with `PYTHONHASHSEED=0` as set by the workflow. Before changing simulation rules or serialization, verify that the current checkpoint and completed draws still reproduce the saved digest. Prefer a checkpoint boundary for incompatible rule changes. Keep the map and slot minute fixed for this campaign. The `--found` option is for a new, empty directory only.

To check a separate checkout of the data branch, run the following from the code checkout in the same Linux environment as the worker. The verifier ignores the cache, reconstructs the last published state, checks the archive and exits without writing or advancing.

~~~sh
PYTHONHASHSEED=0 python -m src.live.orrava ../orrava-live --verify
~~~

Run the clock, archive and recovery tests without touching the live world.

~~~powershell
$env:PYTHONHASHSEED = "0"
py -3.14 -B -m unittest discover -s tests -p test_orrava_live.py -v
~~~
