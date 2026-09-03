# Contributing

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Checks

Both of these run in CI on every push and pull request; run them before pushing.

```bash
pytest        # unit tests
ruff check .  # lint (add --fix to autofix imports and formatting nits)
```

The suite stubs every JSON-RPC call and points the store at a temporary SQLite
file, so it never touches a public endpoint or `store/chainpulse.db`. A test
that needs network access does not belong in it — stub `Collector._rpc` instead
(see `tests/test_collectors.py`).

## Adding a check

Every observability rule is one function in `checks/`, and the pieces fit
together in a fixed shape:

1. Put the thresholds in `config.py`. Nothing in `checks/` should contain a
   magic number — the point of the demo is that every flag traces back to one
   named config value.
2. Write `checks/<name>.py` with a `check_<name>(poll, ...) -> dict` returning
   `check_name`, `severity` (`ok` / `warn` / `crit`), `rule`, `message`,
   `value`, and `threshold`. `rule` is a human-readable restatement of the
   thresholds; it is what gets read aloud off the dashboard row.
3. Handle `poll["success"] is False` explicitly. A failed poll must produce a
   result, not silence — silence renders as healthy.
4. Register it in `checks/runner.py`.
5. Add `tests/test_<name>.py` covering ok, warn, crit, the failed-poll path,
   and whatever "not enough data yet" state the check has. Checks that fire on
   a cold start are worse than useless.

New checks need no dashboard work: `/api/health` and the incident timeline are
driven by whatever check names appear in the `check_results` table.

## Adding a chain

Add `collectors/<chain>.py` exposing a `poll() -> PollResult`, give the chain an
entry in `POLL_INTERVAL_SEC`, `FRESHNESS_WARN_SEC`, `FRESHNESS_CRIT_SEC`, and
`REQUIRED_BLOCK_FIELDS`, then register the collector in `main.py`. Keep the
collector free of check logic — it hits the endpoint and returns metrics,
nothing more.

## Style

`ruff` settles formatting. Beyond that: comments explain *why* a threshold or
workaround exists, not what the line does — the Solana transfer-count note in
`collectors/solana.py` and the pagination cap in `config.py` are the model.
