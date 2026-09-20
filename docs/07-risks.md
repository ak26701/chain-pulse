# Risks, with kill criteria

Every risk here has a condition that would falsify the thesis. A risk register
without those is a list of worries.

## 1. Alert fatigue makes the product worse than nothing

**The most likely way this dies.** A verification product that cries wolf gets
set to advisory, then ignored, then cancelled. Every threshold is a
false-positive generator, and vendor data is genuinely noisy — legitimate
market moves look like jumps, publication schedules look like staleness.

The architecture takes this seriously in three places: an outage fires exactly
one assertion rather than nine; `schema_drift` reports a transition once rather
than alarming forever; and the ECB contract's freshness bound is set to three
and a half days specifically because a daily-published feed is *supposed* to be
a day old, and a naive threshold would fire every evening.

That is necessary and nowhere near sufficient. Thresholds are hand-set
constants, and at a hundred contracts per customer, hand-setting does not
scale. Learned baselines and per-assertion suppression are the real answer and
are not built.

**Kill criterion:** if median flagged-assertions-per-customer-per-week does not
fall as contracts-per-customer rises, the product does not scale past a pilot,
and no amount of selling fixes it.

## 2. Density never materialises

Cross-customer corroboration is the moat, and it needs many customers on the
*same* vendor. Chasing the nearest deals produces a hundred customers across a
hundred vendors and no moat at all.

This failure is insidious because every individual decision that causes it is
defensible, and the aggregate looks like growth right up until a funded
competitor arrives and there is nothing to defend with.

**Kill criterion:** by the end of year 3, if fewer than three vendors have five
or more customers monitoring them, stage 2 is not happening. The right response
is to stop pricing the company as a network-effect business and run it as a
profitable tool — which is a fine outcome, just a different one, and the
mistake is refusing to notice.

## 3. Buyers accept the risk instead of paying to remove it

Teams have lived with unverified vendor data for decades. "We'd notice" is a
real answer, and often true enough. The purchase may keep losing to doing
nothing — the hardest competitor in enterprise software.

Regulation helps in Tier 1 by converting preference into obligation. Outside
regulated segments, this is the core commercial risk.

**Kill criterion:** if win rate against "do nothing" stays below 20% in
non-regulated segments after 50 qualified opportunities, the company is a
compliance product. That is a smaller, slower business and should be run and
funded as one rather than as horizontal infrastructure.

## 4. Enforcement is too frightening to adopt

The gate is the product, and a circuit breaker that wrongly blocks a pricing
feed causes an incident rather than preventing one. Customers will reasonably
insist on advisory mode indefinitely — and advisory mode is a dashboard, which
is cancellable.

The mitigations are real: `on_stale` is explicit per contract, the gated
assertion list is a deliberate subset (latency degradation does not stop
settlement), and fail-open must be asked for by name. But the first time a gate
blocks a healthy feed at a real customer, the product's credibility is spent.

**Kill criterion:** if fewer than 30% of contracts are on a blocking gate by
month 18, the value proposition has quietly collapsed into monitoring.

## 5. A hyperscaler or Datadog bundles it

Adequate and free beats excellent and paid for most buyers.

Mitigation is partial: depth in regulated critical paths where evidence matters
more than adequacy, and the vendor side, which a platform vendor is poorly
placed to sell because their customers are the other side of the dispute. The
timeline defence is the two to three years it takes to build density.

**Kill criterion:** none. This is a risk to be raced, not managed. If a
credible bundled offering ships before vendor density exists, sell.

## 6. Vendors refuse to participate, or retaliate

Stage 3 assumes vendors buy in. Some will instead prohibit benchmarking in
their terms, rate-limit aggressively, or pressure customers — and a vendor
threatening a customer's contract is a fight the customer will not pick.

The aggregate benchmark is also legally more delicate than it looks: publishing
comparative reliability data about named companies invites disputes, and
aggregated customer telemetry raises contractual questions with the customers
who produced it.

**Kill criterion:** if the first three vendor conversations end in legal
threats rather than commercial interest, stage 3 is a decade out, and the
company must be underwritten on stage 1 and 2 alone.

## 7. Technical debt in what is built here

Honest inventory of the current implementation:

- **SQLite with one shared connection.** Correct for one process and a handful
  of sources. It is not the multi-tenant storage layer, and the ledger's
  read-tip-then-append becomes a real distributed-systems problem the moment
  there is more than one writer.
- **Polling only.** Sources that push (webhooks, streams) are not covered, and
  polling leaves a window between verification and use that inline enforcement
  would close.
- **Shallow schema snapshots.** Only the immediate level at `schema_scope`. A
  type change three levels down is invisible unless a metric addresses it.
- **Hand-set thresholds.** See risk 1.
- **The ledger proves consistency, not truth.** Without external anchoring, a
  sufficiently determined operator could rewrite the whole chain. The code says
  so in `ChainVerification.claim` rather than letting a passing check be quoted
  as more than it is.

None of these are hidden, and none block the stage-1 product. All of them
become load-bearing at the first enterprise deployment.

## 8. The founding bet is simply wrong

The thesis is that inbound-data verification becomes a distinct category with
its own budget, rather than a feature absorbed into observability or API
management.

It could be a feature. Many plausible categories were. The evidence that it is
not: the buyer is different (risk, not platform), the architecture is different
(no producer instrumentation), the enforcement point is different (before the
decision, not after the fact), and regulation has created a line item that
observability budgets do not cover.

**Kill criterion:** if after 100 enterprise conversations the recurring answer
is "we'd put this in our Datadog contract," the category does not exist
independently and the correct move is to sell to Datadog early, at a good
price, rather than to spend three years proving the point.
