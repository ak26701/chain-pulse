# CLAUDE.md

Chain Pulse: a data observability layer for onchain data pipelines. Two
collectors poll public Ethereum and Solana RPC endpoints, five checks run
against every poll, results land in SQLite, and a Flask dashboard renders
current health plus an incident timeline. See `README.md` for the thesis and
the demo script.

## Commands

```bash
pip install -r requirements-dev.txt   # runtime deps + pytest + ruff
pytest                                # full suite, ~0.5s, no network
ruff check .                          # lint (--fix autofixes imports)
python3 main.py                       # the poller (runs forever)
python3 dashboard/server.py           # the dashboard, http://127.0.0.1:5050
```

In Claude Code on the web, `.claude/hooks/session-start.sh` has already built
`.venv` and put it on `PATH`, so `pytest` and `ruff` are ready to run.

## Architecture

The data path is one-directional and each layer only knows about the one below
it:

```
collectors/  ->  PollResult  ->  store/db.py  ->  checks/  ->  dashboard/
```

- **`collectors/`** hit an RPC endpoint and return a `PollResult` (see
  `collectors/base.py`). They contain zero check logic and never decide whether
  something is healthy — they report numbers, including a top-level
  field-name→type `schema_snapshot` of the raw response.
- **`checks/`** are pure functions over a poll dict plus recent history. Each
  returns `check_name`, `severity` (`ok`/`warn`/`crit`), `rule`, `message`,
  `value`, `threshold`. `checks/runner.py` runs all five and persists them.
- **`store/db.py`** is a module-level SQLite singleton in WAL mode, shared by the
  poller (writer) and dashboard (reader) processes. Two tables: `polls` and
  `check_results`.
- **`dashboard/server.py`** is read-only over the store.

## Conventions that matter here

- **Every threshold lives in `config.py`.** No magic numbers inside `checks/` —
  the demo's whole point is that a flagged incident traces back to one named
  config value, and the `rule` string in each result restates it in English.
- **A failed poll must produce a full set of check results.** Every check has an
  explicit `poll["success"] is False` branch. A check that stays silent on
  failure renders as green on the dashboard, which is the exact failure mode
  this project exists to catch.
- **Checks must not fire on a cold start.** The statistical checks
  (`volume_anomaly`, `latency`) return `ok` with an "insufficient baseline"
  message until they have `*_MIN_SAMPLES` points.
- **Collector degradation is partial, not total.** A `getLogs` or signature-
  pagination failure nulls out `transfer_count` for that poll; it does not fail
  the poll, because the block metadata is still good.
- Comments explain *why* a threshold or workaround exists (see the Solana
  transfer-count note in `collectors/solana.py`), not what a line does.

## Testing

`tests/` mirrors the module layout. Two rules:

- **Never hit the network.** Stub `Collector._rpc` with a scripted responder —
  `stub_rpc` in `tests/test_collectors.py` is the pattern.
- **Never touch the real database.** Use the `temp_db` fixture, which repoints
  `config.DB_PATH` at a tmp file and resets the `store.db` connection singleton.
  The `poll` fixture builds poll-row dicts.

Adding a check or a chain: `CONTRIBUTING.md` has the step-by-step.
