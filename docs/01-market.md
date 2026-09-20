# Market

## How this number was built

Top-down market numbers are worthless, so this is bottom-up: countable firms,
an estimate of how many external data dependencies each has that are worth
monitoring, and a price per dependency. Every input is arguable and stated so
it can be argued with.

The pricing unit is **the monitored contract**: one declared source with its
assertions and its gate, priced per month. It is the unit customers can reason
about, it maps to how the product actually works, and it expands naturally as
the vendor estate is onboarded.

| Segment | Firms | Contracts each | $/contract/mo | ACV | TAM |
|---|---:|---:|---:|---:|---:|
| Tier 1 — large regulated financial entities | 8,000 | 120 | $250 | $360,000 | $2.88B |
| Tier 2 — mid-market regulated & data-intensive | 45,000 | 35 | $200 | $84,000 | $3.78B |
| Tier 3 — software cos with production vendor deps | 120,000 | 12 | $120 | $17,280 | $2.07B |
| **Total** | **173,000** | | | | **$8.73B** |

**Tier 1** is banks, insurers, asset managers, market infrastructure and large
payment institutions in the EU, UK, US and developed APAC — the population with
formal third-party risk obligations and a named executive who owns them. 8,000
is a deliberately conservative read of "large": DORA's scope alone is commonly
put at roughly 20,000 EU financial entities, but most are small. The 120
contracts per firm is the load-bearing assumption and the one to attack first;
it reflects market data, reference data, KYC/AML, sanctions, payment rails,
custody and corporate actions feeds, and it could plausibly be half that or
triple.

**Tier 2** is fintech, insurtech, healthtech, logistics and energy trading —
firms where external data is in the critical path but the compliance obligation
is weaker or indirect. They buy after an incident rather than before an audit.

**Tier 3** is the long tail of software companies with production vendor
dependencies. Lowest ACV, highest churn, and mostly valuable as the funnel that
feeds the tiers above and as the source of cross-customer density.

At this pricing shape:

| Share captured | Revenue | At 12× ARR |
|---|---:|---:|
| 5% | $0.44B | ~$5B |
| 10% | $0.87B | ~$10B |
| 15% | $1.31B | ~$16B |

## What this says about the ambition

An $8.7B TAM at per-contract pricing supports a very good company. Capturing
10% is a $10B outcome, which comfortably justifies raising a few hundred
million dollars across a decade and returns a fund several times over.

**It does not by itself support raising billions.** That distinction matters
enough to state directly rather than bury, because it is the single most
important thing a serious investor will test. Companies that absorb that much
capital have revenue that is not bounded by the number of contracts they
monitor. For this business there are three specific paths past the ceiling, and
they are not equally credible:

1. **Estate expansion (high confidence).** The 120-contract assumption is what
   a firm *has*, not what it monitors on day one. Real land deals cover three
   to ten contracts. The entire per-customer growth story for five years is
   moving from ten to a hundred within accounts that already bought — which is
   why net revenue retention is the metric that matters far more than logo
   count, and why the model runs at 125% blended.

2. **The vendor side (medium confidence).** Once the cross-customer benchmark
   is authoritative, data vendors become buyers: of visibility into what their
   customers see, of the ability to contest findings, and of verified
   reliability as a commercial asset they can sell against. This roughly
   doubles the addressable population and carries near-zero marginal cost. It
   depends entirely on the benchmark becoming authoritative, which is a
   consequence of stage 2 and cannot be forced.

3. **Settlement and underwriting (speculative — do not underwrite it).** SLA
   credits computed against a tamper-evident record, then insurance against
   data-failure risk. Revenue decoupled from seats. This is the path that
   produces a genuinely generational outcome, and it is far enough out that
   including it in a base case would be dishonest. It is a reason to build the
   evidence ledger now, not a reason to project revenue from it.

**The honest summary: the base case here is a strong multi-billion-dollar
company. The generational outcome is real but conditional, and it depends on
path 2 working, which depends on the density strategy being executed with more
discipline than most companies manage.**

## Why the incumbents have not taken it

**Datadog and the APM incumbents** monitor systems you control by putting an
agent on them. Their synthetic monitoring can tell you a vendor endpoint
returned 200 in 180ms. It has no opinion on whether the number inside the
response was right, because it has no model of what the response is supposed to
contain. Extending to semantic verification means building a contract
abstraction, a per-source statistical baseline, and an enforcement path — a
different product with a different buyer, sold into the same accounts. They
could. It is not adjacent to their roadmap, and their buyer is the platform
team, not the risk owner.

**Monte Carlo, Bigeye, Anomalo** solve the shape of this problem one layer
downstream, in the warehouse. Their entire architecture assumes access to the
data at rest, in a system you own, where you can run SQL against it and read
query logs for lineage. None of that holds at an API boundary. Their checks
also fire after the data has landed, which is after the decision. Moving
upstream means abandoning their core architectural assumption.

**API gateways and service meshes** sit in exactly the right place in the
network and have exactly the wrong abstraction. They think in routes, status
codes and latency. A gateway can rate-limit a vendor; it cannot tell you the
vendor's EUR/USD quote moved 8% in ninety seconds and is probably a unit error.

**Status pages** are self-reported by the party with the strongest incentive to
under-report, and are updated after human confirmation — routinely an hour or
more after the degradation a customer already absorbed.

The gap is real and structural rather than accidental: each incumbent would
have to give up a core architectural assumption to cover it. That is the
strongest argument for the category existing and the weakest protection once
someone decides to move, which is what the moat section is about.

## Beachhead

**Digital-asset infrastructure and crypto-native financial institutions**, then
FX and market data.

Not because it is the biggest market — it is not, by a wide margin — but
because it is the fastest place to prove the product and earn the right to sell
to Tier 1:

- **The pain is undisputed.** Feeds are young, providers are thin, reorgs and
  silent RPC lag are routine, and every participant has a story about acting on
  bad data.
- **Consequences are immediate and denominated in money**, which makes the ROI
  conversation short.
- **No incumbent is present.** Nobody is defending the account.
- **Cycles are weeks, not quarters**, which matters enormously when the
  objective is iteration speed rather than revenue.
- **The institutions entering the space arrive with Tier 1 compliance
  expectations and no Tier 1 tooling** — the cleanest possible bridge into the
  segment that actually pays.

The two chain contracts in this repository are that beachhead, built. The FX
contract next to them is the proof that the same engine covers the general
case with no code — which is the thing to demonstrate in the second meeting,
after the chain demo has established credibility in the first.
