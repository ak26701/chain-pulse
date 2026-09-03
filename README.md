# Chain Pulse

A data observability layer for onchain data pipelines — applied to live Ethereum and Solana feeds.

## Thesis

As more institutions build products, treasury operations, and settlement logic on top of blockchain data, the reliability of the *pipeline delivering that data* starts to matter as much as the data itself. A stale RPC node, a silently reorged block, an API response that quietly changed shape, or an unannounced spike or drop in transfer volume can all look identical to "everything is fine" if nothing is watching for them.

Traditional enterprise data platforms have a mature answer to this: data observability — freshness checks, completeness checks, schema drift detection, anomaly detection, and latency tracking, run continuously against every pipeline and surfaced the moment something looks wrong. Crypto data infrastructure has largely skipped this discipline. Block explorers show you the latest block; they don't tell you your feed has been silently stalled for six minutes, or that the API you're ingesting from just added an undocumented field.

Chain Pulse applies the standard observability toolkit to onchain data feeds: it polls live public endpoints for Ethereum and Solana, runs five concrete checks against every poll, persists the full history, and surfaces current health plus a flagged-incident timeline on a live dashboard. It's a narrow proof of concept, not a monitoring platform — the point is to demonstrate that this category of problem exists in onchain data infra and that the same techniques used for enterprise pipelines apply directly.

## Architecture

```
collectors/         one lightweight poller per chain, pure "hit the RPC, return metrics"
  base.py             shared PollResult dataclass + schema snapshotting
  ethereum.py         public JSON-RPC (ethereum-rpc.publicnode.com), no API key
  solana.py           public JSON-RPC (api.mainnet-beta.solana.com), no API key

checks/              one function per observability rule, each returns a severity + message
  freshness.py         is the latest block/data point within expected recency?
  completeness.py      are required fields present; did the block sequence regress?
  schema_drift.py      did the response's field shape change since the last poll?
  volume_anomaly.py    is this interval's transfer count a statistical outlier (z-score)?
  latency.py           is this poll's response time abnormal vs. absolute floor or own baseline?
  runner.py            runs all five against a poll, persists results

store/
  db.py                SQLite (WAL mode) - polls table + check_results table

dashboard/
  server.py            Flask API over the SQLite store
  static/index.html    single-page dashboard (vanilla JS, no build step, auto-refresh)

main.py              orchestrates both collectors on independent poll intervals
config.py            every threshold and endpoint lives here, not scattered in check logic
```

### Data flow

1. `main.py` runs each collector on its own thread and interval (Ethereum every 15s, Solana every 12s — public RPC-friendly cadences).
2. Each poll produces a `PollResult`: block number, block timestamp, tx count, a fee/gas metric, USDC transfer activity for the interval, response latency, and a snapshot of the raw response's top-level field names/types.
3. The poll is inserted into `polls` (SQLite).
4. `checks/runner.py` pulls recent history for that chain and runs all five checks against the new poll, inserting each result into `check_results`.
5. `dashboard/server.py` reads both tables and serves `/api/health`, `/api/incidents`, and `/api/timeseries/<chain>` to the single-page frontend, which polls every 5 seconds.

## The checks

| Check | Rule | Severity trigger |
|---|---|---|
| **Freshness** | `poll_time - block_timestamp` must stay under a per-chain threshold | warn/crit at 60s/180s (Ethereum), 30s/90s (Solana) |
| **Completeness** | required top-level fields must be present; block number must not regress vs. the previous successful poll | crit on any missing field or a backwards block number (reorg-like event) |
| **Schema drift** | current poll's field-name/type snapshot compared against the last successful poll | crit on removed fields or type changes, warn on new fields |
| **Volume anomaly** | z-score of USDC transfer activity vs. a rolling 20-poll baseline (min 5 samples before it will fire) | warn at \|z\| > 2.5, crit at \|z\| > 4.0 |
| **Latency** | response time vs. an absolute floor, and vs. this source's own rolling mean once a baseline exists | warn/crit at 2000ms/6000ms absolute, or 3x/6x rolling mean |

Every threshold lives in `config.py` — nothing is hardcoded inside the check logic, so the rule that fired is always traceable to one line of config.

### Why USDC transfer *count*, not volume, on Solana

Ethereum's `Transfer(address,address,uint256)` log carries the transferred amount directly, so transfer volume is summed straight from `eth_getLogs`. Solana's SPL Token `transfer` instruction (unlike `transferChecked`) doesn't reference the mint account at all, so there's no cheap way to filter logs by asset and sum amounts without indexing every instruction. Instead, Solana's volume-anomaly signal is the count of new transaction signatures touching the USDC mint account (`getSignaturesForAddress`) — a defensible proxy for "USDC-related activity this interval" that doesn't require running an indexer.

## Running it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# terminal 1: the poller (runs forever, Ctrl-C to stop)
python3 main.py

# terminal 2: the dashboard
python3 dashboard/server.py
# then open http://127.0.0.1:5050
```

Both processes share `store/chainpulse.db` (SQLite in WAL mode, so concurrent reads/writes across the two processes are safe). Let the poller run for at least an hour before a demo — the dashboard is far more convincing with real trend data (a rolling baseline that's actually been built up, latency history, maybe a genuine incident) than a fresh, empty database.

## Development

```bash
pip install -r requirements-dev.txt   # runtime deps + pytest + ruff

pytest                                # unit tests
ruff check .                          # lint
```

The suite stubs every JSON-RPC call and points the store at a temporary SQLite
file, so it runs offline in well under a second and never touches
`store/chainpulse.db`. Both commands run in CI on every push and pull request
(`.github/workflows/ci.yml`, against Python 3.9/3.11/3.13).

`CONTRIBUTING.md` covers adding a check or a chain.

## Demo script (~10 minutes)

1. Open the dashboard. Point at the health cards: each source shows a green/yellow/red status derived from the worst of its five checks, plus the specific check breakdown underneath.
2. Point at the trend charts: latency and USDC transfer activity over the actual polling window, not synthetic data.
3. Scroll to the incident timeline. If nothing has fired yet, explain the rule for whichever check is closest to its threshold (e.g. "Solana freshness sits around 15s against a 30s warn threshold — that gap is Solana's finality lag, not a problem, and this is exactly the kind of threshold-tuning judgment call a real observability layer has to make").
4. If an incident *has* fired (a schema field appeared/disappeared, a volume z-score spike, a latency blip), click into it and read the rule string directly off the row — every flag traces back to one config threshold and one check function.
5. Close with the thesis: this is the same checklist a data engineer runs against an internal Kafka pipeline, applied to a public blockchain feed — and almost nothing in crypto data infra runs it today.

## Scope and limits

- Two chains, one tracked asset (USDC), five checks — depth over breadth, by design.
- Freshness/latency thresholds are hand-tuned constants in `config.py`, not learned; they're a reasonable starting point tuned against observed baseline behavior, not a claim of statistical rigor.
- The volume-anomaly baseline itself is read fresh from SQLite on every check, so it survives a restart of `main.py`. What *doesn't* survive a restart is each collector's in-memory polling cursor (last block number seen on Ethereum, last signature seen on Solana) — the first poll after a restart falls back to a wider default window, so that one poll's transfer count isn't perfectly comparable to the steady-state ones around it.
- No alerting/paging integration - the dashboard is the alert surface for this proof of concept.
