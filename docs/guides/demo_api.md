# Clashvergence demo API

This guide describes the local source and its container configuration. Run commands from the repository root. Hosted settings and service availability require separate verification.

The public demo API wraps the simulation in bounded, ephemeral observer
sessions. It does not use the local game server, save files, player actions, or
per-turn LLM calls.

## Run locally

Install the optional OpenAI dependency when final-history generation is needed:

```powershell
py -3.14 -m pip install -r requirements-demo.txt
```

Copy the relevant values from `.env.example` into the local environment, then
start the service:

```powershell
py -3.14 -m src.api.demo_server
```

The original command `python -m src.demo_server` remains available.
For a container host, build with `Dockerfile.demo`. The service honors the
platform-standard `PORT` variable when `CLASHVERGENCE_DEMO_PORT` is unset and
runs as an unprivileged container user.

It listens on `127.0.0.1:18766` by default. In production, keep it behind an
HTTPS reverse proxy and set `CLASHVERGENCE_DEMO_ALLOWED_ORIGINS` to the exact
website origin. `OPENAI_API_KEY` belongs only in this Python service.
Set the same high-entropy `CLASHVERGENCE_DEMO_PROXY_SECRET` in this service and
the Cromblog deployment so callers cannot bypass the website proxy.
The service refuses a non-loopback bind when that secret is empty. The
`CLASHVERGENCE_DEMO_ALLOW_INSECURE_NO_PROXY_SECRET=1` escape hatch is only for
an isolated local network and must stay disabled in production.

## Browser contract

- `POST /demo/sessions` creates a session from World Builder `MapData`.
- `GET /demo/sessions/{id}` returns the latest observer state.
- `POST /demo/sessions/{id}/advance` completes exactly one turn.
- `POST /demo/sessions/{id}/history` generates one focal-faction history.
- `DELETE /demo/sessions/{id}` releases the session.
- `GET /healthz` is an unauthenticated platform health probe that returns only
  `{ "ok": true }`; every `/demo/*` route still requires the shared proxy
  secret when one is configured.

The create body accepts `map`, `num_factions`, `seed`, and `target_turns`.
History accepts `faction_name` and a length of `abridged`, `standard`, or
`long`.

## Operational limits

The default manager accepts no more than 20,000 hexes, 96 regions, 10 factions,
500 target turns, 64 concurrent sessions, and three uncached history generations
per session. It also bounds concurrent and hourly history calls. Sessions expire
after 30 minutes without an advance or history request; observer-only `GET`
requests do not extend that lifetime. Limits are checked server-side even when
the browser has already shown a warning.

The service bounds concurrent requests, but the public website or hosting edge
must also rate-limit session creation and advancement per client. The Python
service intentionally does not trust a browser-supplied client-IP header.

Simulation state and RNG state live in one Python process. Run one service
process for this MVP; multiple workers would need a shared session store or
sticky routing. Simulation turns are isolated from one another even though the
legacy engine uses Python's process-global random generator.

Each completed turn records deterministic, bounded facts for every faction.
Only an explicit history request calls the OpenAI Responses API, and results
are cached by turn, faction, length, prompt version, and model. Missing AI
credentials return `503` without ending or mutating the simulation session.
