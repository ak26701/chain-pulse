# Product

## What is built, and what is claimed

This repository contains a working single-tenant implementation of the stage-1
product. That is a deliberate scope: it is small enough to be real and complete
enough that the architecture either holds up or visibly does not.

| | Status |
|---|---|
| Declarative data contracts (YAML), fully validated at load | **Built** |
| Nine assertion types over any JSON source | **Built** |
| Generic HTTP/JSON collector — new source = a YAML file, no code | **Built** |
| Native collectors for sources needing real retrieval logic | **Built** (Ethereum, Solana) |
| Hash-linked evidence ledger with recomputation-based verification | **Built** |
| Circuit-breaker gate + consumer client (HTTP and in-process) | **Built** |
| Dashboard: health, gate state, trends, flagged assertions, ledger integrity | **Built** |
| Fault-injectable mock vendor for demos and tests | **Built** |
| Multi-tenancy, RBAC, SSO | Not built |
| Alert routing (PagerDuty, Slack, webhooks) | Not built |
| Cross-customer corroboration (stage 2) | Not built — the entire moat |
| Streaming/webhook ingestion; inline proxy enforcement | Not built |
| External anchoring of ledger tips | Not built |

Nothing in the list above is aspirational-labelled-as-shipped. The demo runs;
the tests pass; the screenshots are of the real thing.

## The architecture, and why it is shaped this way

```
contracts/*.yaml          what a consumer expects from a source it does not control
        |
        v
collectors/               retrieval only: return one JSON document
  http_json.py              driven entirely by the contract — the common case
  ethereum.py, solana.py    hand-written, for multi-call/cursored retrieval
        |
        v  RawResult
interlock/observe.py      apply the contract's metric paths + schema scope
        |
        v  Observation
interlock/assertions.py   nine pure rules -> severity + the rule text that fired
        |
        +--> store/db.py       observations + assertion results (SQLite/WAL)
        +--> interlock/ledger.py  hash-linked commitment to the verdict
        +--> interlock/gate.py    allow/deny for downstream consumers
                                        |
                                        v
                            interlock/client.py — what runs in the customer's code
```

Three decisions do most of the work:

**Collectors only retrieve.** A collector returns a JSON document and how long
it took. It does no extraction, no assertion, no storage. This is what makes
onboarding a vendor a config change: the generic HTTP collector plus twenty
lines of YAML covers most sources, and the hard ones drop into the same
pipeline at the same seam. Ethereum's collector is a hundred lines of
cursor-managing RPC logic and is treated identically to a GET request from that
point on.

**Thresholds live in contracts, never in code.** There is deliberately not a
single tunable in `config.py`. A threshold that can be changed outside the
contract is a threshold nobody can prove was in force during an incident — and
the contract is content-hashed into every ledger entry, so a rule quietly
loosened after an outage is visible in the record.

**History is read before the new observation is written.** A rolling baseline
must never include the point being scored against it. It is one line of
ordering in `engine.py` and the difference between a z-score that flags an
outlier and one quietly diluted by it.

## The nine assertions

| Type | What it catches |
|---|---|
| `availability` | The source did not answer at all |
| `latency` | Absolute slowness, and drift against the source's own rolling mean |
| `required_fields` | Fields absent, null, or — where declared — the wrong type |
| `schema_drift` | Fields added, removed or retyped since the last good observation |
| `freshness` | The data is old, or carries a timestamp in the future |
| `range` | A value outside hard bounds — the unit-error tripwire |
| `zscore` | A value outside its own rolling distribution |
| `monotonic` | A sequence went backwards — a reorg, a rollback, a replayed page |
| `jump` | A value moved too far between consecutive observations |

Two design decisions in here were found by testing rather than designed up
front, and both are load-bearing:

**An outage must implicate exactly one assertion.** When a request fails, only
`availability` fires. Every other assertion returns `unknown`, which is
explicitly not `crit`. Marking all nine critical turns one outage into nine
alerts and buries the single line that says what actually broke. The gate
ignores `unknown` entirely, because `availability` already covers the case.

**`schema_drift` detects transitions; `required_fields` holds invariants.** A
vendor that starts serving `price` as `"100.23"` instead of `100.23` trips
`schema_drift` once — and then the new shape *is* the baseline and drift goes
quiet, while every consumer doing arithmetic on that field stays broken. End-to-end
testing caught the gate reopening on the second poll with the type still wrong.
The fix was type declarations in `required_fields`, which re-assert against
every single observation:

```yaml
- id: fields_present
  type: required_fields
  fields:
    price: [int, float]    # "100.23" is not a price
    currency: str
    sequence: int
```

That distinction — change detection versus invariant enforcement — is the kind
of thing that only shows up when you break a real feed on purpose and watch,
which is what `tools/mock_source.py` exists for.

## The gate is the product

A dashboard tells a human that a feed broke. A gate tells the code about to use
that feed not to. By the time a human reads the alert, the pricing job has run.

```python
from interlock.client import InterlockClient

gate = InterlockClient("https://interlock.internal")

with gate.guard("ecb-fx-reference-rates"):
    rate = fx.latest("EURUSD")
    book_trade(rate)          # never runs if the contract is violated
```

Two policies are per-contract because there is no right global answer:

- **`policy`** — how bad it has to get before data stops flowing
  (`block_on_crit`, `block_on_warn`, `advisory`).
- **`on_stale`** — what to do when there is no recent verdict at all.

The second is the one teams get wrong. A gate that keeps serving its last
known-good answer after the engine stopped observing is worse than no gate,
because it is confidently wrong. Failing closed is the default; a feed whose
absence genuinely should not stop the line has to say so explicitly. The same
rule governs the client: an error reaching the gate is not permission to
proceed, and `fail_open=True` has to be asked for by name.

## The evidence ledger

Every verdict is committed to a hash chain:

```
entry_hash = sha256(prev_hash || canonical_json(payload))
```

Altering or deleting any historical entry invalidates every hash after it, so
tampering is detectable by recomputation rather than trust.

**What this proves, stated precisely:** that the record is internally
consistent and has not been edited since it was written. **What it does not
prove:** that the operator wrote the truth in the first place. Getting to the
stronger claim means periodically publishing a tip hash somewhere the operator
does not control — which the chain makes possible and does not itself provide.
`ChainVerification.claim` says this out loud in its own output, including the
weaker claim a partial verification is entitled to make, specifically so that a
passing check cannot be quoted as more than it is.

This is ordinary hash-chaining — the same construction as a git commit history
— and it is deliberately not a distributed ledger.

It earns its place in stage 1 for three reasons: regulated buyers ask for
immutable audit trails and it answers that in one sentence; it is the substrate
stage 4 settlement would need and is nearly free to build now and impossible to
retrofit over history that was not chained; and it disciplines the product
internally, since a verdict that gets committed is a verdict that has to be
worth committing.

## Contracts as the unit of work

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
  eur: {path: $.rates.EUR}
  quote_date: {path: $.date, format: date}
assertions:
  - {id: eur_plausible, type: range, metric: eur, min: 0.5, max: 2.0}
  - {id: eur_no_sudden_jump, type: jump, metric: eur, warn_pct: 2, crit_pct: 5}
gate:
  policy: block_on_crit
  on_stale: block
  assertions: [reachable, envelope_fields_present, eur_plausible, eur_no_sudden_jump]
```

That file is the entire integration. The engine has no idea this is foreign
exchange; the same twenty lines work for a KYC vendor or a partner's inventory
API.

Contracts are validated exhaustively at load, and loading is all-or-nothing. A
typo cannot silently drop a source from monitoring — a source nobody noticed
went unmonitored is precisely the failure the product exists to prevent.

## Roadmap, in dependency order

1. **Alert routing and multi-tenancy.** Table stakes; nothing sells without them.
2. **Contract inference.** Watch a source for a week, propose a contract.
   Onboarding is the adoption bottleneck: ten contracts is an afternoon, three
   hundred is a project nobody starts.
3. **Inline enforcement.** A proxy mode that verifies in the request path,
   removing the gap between "verified 4 seconds ago" and "using it now" — and
   removing the integration burden from consumer code entirely.
4. **Cross-customer corroboration.** The moat. Requires density within a vendor,
   which is why it is fourth and not first.
5. **Vendor-side product.** Requires the benchmark to be authoritative.
6. **Ledger anchoring.** Publish tips externally; upgrade the evidence claim.
