# Interlock

**Continuous verification of data your systems depend on but do not control.**

Your infrastructure monitoring watches services you own. Your data observability
watches tables in your warehouse. Neither watches the boundary where a third
party hands you the data your pricing, settlement and eligibility decisions run
on — and that boundary fails silently, semantically, and expensively.

Interlock makes that boundary an explicit contract, verifies it on every poll,
commits every verdict to a tamper-evident ledger, and **blocks bad data from
reaching consumers** rather than reporting on it afterwards.

> **The venture case lives in [`docs/`](docs/README.md)** — thesis, bottom-up
> market sizing, GTM, moat, a runnable operating model, and a risk register with
> kill criteria. This file is about the code.

This repository began as *Chain Pulse*, an observability prototype for onchain
data feeds. Those two chain feeds are still here, now as the hardest instance of
the general case rather than the whole product — see
[`docs/00-thesis.md`](docs/00-thesis.md) for why that reframing happened.

---

## Run it

No network access required — `tools/mock_source.py` is a local vendor API you
can break on demand.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python3 tools/mock_source.py --port 8099       # terminal 1: a breakable vendor
python3 main.py --only demo-mock-pricing       # terminal 2: the engine
python3 dashboard/server.py                    # terminal 3: the dashboard
```

Open <http://127.0.0.1:5050>, let it collect for a minute, then break the feed:

```bash
curl "http://127.0.0.1:8099/control?fault=retype"        # price becomes a string
curl "http://127.0.0.1:8099/control?fault=stale"         # timestamps stop moving
curl "http://127.0.0.1:8099/control?fault=jump"          # a 40% price move
curl "http://127.0.0.1:8099/control?fault=schema_remove" # a field disappears
curl "http://127.0.0.1:8099/control?fault=none"          # recover
```

Within one poll the assertion fires, the gate closes, and any consumer calling
the gate stops. Faults available: `slow`, `error`, `stale`, `schema_add`,
`schema_remove`, `retype`, `jump`, `negative`, `flatline`, `desequence`.

Drop `--only demo-mock-pricing` to also watch live Ethereum, Solana and ECB FX
reference rates over public endpoints (no API keys; they need outbound
network).

```bash
python3 main.py --once      # one cycle per contract, then exit — useful in CI
pytest                      # 161 tests
```

---

## How it works

```
contracts/*.yaml          what a consumer expects from a source it does not control
        |
        v
collectors/               retrieval only: return one JSON document
  http_json.py              driven entirely by the contract — the common case
  ethereum.py, solana.py    hand-written, for multi-call / cursored retrieval
        |
        v  RawResult
interlock/observe.py      apply the contract's metric paths and schema scope
        |
        v  Observation
interlock/assertions.py   nine pure rules -> severity + the rule text that fired
        |
        +--> store/db.py          observations + assertion results (SQLite/WAL)
        +--> interlock/ledger.py  hash-linked commitment to the verdict
        +--> interlock/gate.py    allow / deny for downstream consumers
                                          |
                                          v
                              interlock/client.py — runs in the consumer's code
```

| Path | What it is |
|---|---|
| `contracts/` | One YAML file per monitored source. The unit of work. |
| `interlock/contract.py` | Contract model, loader, and exhaustive validation |
| `interlock/assertions.py` | The nine assertion types |
| `interlock/ledger.py` | Hash chaining and recomputation-based verification |
| `interlock/gate.py` | Circuit-breaker policy |
| `interlock/client.py` | Consumer-side clients (HTTP and in-process) |
| `interlock/engine.py` | One cycle: fetch → observe → assert → persist → commit |
| `collectors/` | Retrieval. Generic HTTP, plus native collectors |
| `dashboard/` | Flask API and single-page dashboard |
| `tools/mock_source.py` | A vendor API you can break on purpose |
| `model/saas_model.py` | The operating model behind `docs/05-financial-model.md` |

---

## Adding a source

A new source is a YAML file. No Python, no deploy of collector code.

```yaml
apiVersion: interlock/v1
id: ecb-fx-reference-rates
tier: critical
source:
  type: http_json
  url: https://api.frankfurter.dev/v1/latest?base=USD&symbols=EUR,GBP,JPY
poll:
  interval_sec: 300
metrics:
  eur:        {path: $.rates.EUR}
  quote_date: {path: $.date, format: date}
assertions:
  - {id: reachable, type: availability}
  - {id: eur_plausible, type: range, metric: eur, min: 0.5, max: 2.0}
  - {id: eur_no_sudden_jump, type: jump, metric: eur, warn_pct: 2, crit_pct: 5}
gate:
  policy: block_on_crit
  on_stale: block
  assertions: [reachable, eur_plausible, eur_no_sudden_jump]
```

The engine has no idea this is foreign exchange. The same file shape works for
a KYC vendor or a partner's inventory API.

Sources needing real retrieval logic — several calls per observation, cursors
carried between polls, response-dependent follow-ups — get a native collector
(see `collectors/ethereum.py`) and declare `source: {type: native:ethereum}`.
From the `RawResult` onward, the pipeline is identical.

### The nine assertions

| Type | What it catches |
|---|---|
| `availability` | The source did not answer |
| `latency` | Absolute slowness, and drift vs the source's own rolling mean |
| `required_fields` | Fields absent, null, or — where declared — the wrong type |
| `schema_drift` | Fields added, removed or retyped since the last good observation |
| `freshness` | The data is stale, or carries a timestamp in the future |
| `range` | A value outside hard bounds — the unit-error tripwire |
| `zscore` | A value outside its own rolling distribution |
| `monotonic` | A sequence went backwards — a reorg, a rollback, a replayed page |
| `jump` | A value moved too far between consecutive observations |

Contracts are validated exhaustively at load, and loading is all-or-nothing: an
unknown assertion type, a metric reference that resolves to nothing, a gate
pointing at a renamed assertion all fail at startup. A typo must not silently
drop a source from monitoring — a source nobody noticed went unmonitored is the
exact failure this prevents.

---

## Using the gate

```python
from interlock.client import InterlockClient

gate = InterlockClient("http://127.0.0.1:5050")

with gate.guard("ecb-fx-reference-rates"):
    rate = fx.latest("EURUSD")
    book_trade(rate)          # never runs if the contract is violated
```

`guard` raises `GateClosed` carrying the decision, so the log names the
assertions that failed rather than saying something went wrong. `LocalGateClient`
does the same by reading the store directly, with no HTTP hop.

**An error reaching the gate is not permission to proceed.** Both clients fail
closed by default; `fail_open=True` exists for feeds whose absence genuinely
should not stop the line, and has to be asked for by name. The API answers
`409` when it blocks, which the client treats as a verdict rather than a
transport failure — a distinction found by testing, since `raise_for_status()`
would otherwise have replaced "quote_fresh failed" with "could not reach the
gate".

---

## Three things worth knowing about the design

**An outage implicates exactly one assertion.** When a request fails, only
`availability` fires; everything else returns `unknown`, which is deliberately
not `crit`, and which the gate ignores. Marking all nine critical turns one
outage into nine alerts and buries the line that says what broke.

**`schema_drift` detects transitions; `required_fields` holds invariants.** A
vendor serving `price` as `"100.23"` trips drift once — and then the new shape
*is* the baseline and drift goes quiet while every consumer doing arithmetic
stays broken. End-to-end testing caught the gate reopening with the type still
wrong. Hence type declarations in `required_fields`, re-asserted on every
observation.

**The ledger proves consistency, not truth.** `entry_hash = sha256(prev_hash ||
canonical_json(payload))`, so editing history invalidates every hash after it.
That proves the record has not been altered since it was written — not that the
operator wrote the truth. The stronger claim needs tip hashes published
somewhere the operator does not control. `ChainVerification.claim` states the
distinction in its own output, including the weaker claim a partial
verification is entitled to, so a passing check cannot be quoted as more than
it is.

---

## Limits

- **SQLite, one shared connection.** Right for one process and a handful of
  sources; not the multi-tenant storage layer. The ledger's read-tip-then-append
  becomes a distributed-systems problem with more than one writer.
- **Polling only.** Webhook and streaming sources are not covered, and polling
  leaves a window between verification and use.
- **Thresholds are hand-set constants** in each contract. Learned baselines are
  the real answer at a hundred contracts per customer and are not built.
- **Schema snapshots are shallow** — the immediate level at `schema_scope` only.
- **Single tenant.** No auth, no RBAC, no alert routing.
- **The database schema is versioned** and refuses to open a file written by a
  different version rather than corrupting it. There is no migration path yet.
