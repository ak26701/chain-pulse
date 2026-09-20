# Thesis

## The honest framing first

Nobody can engineer a generational company on request, and anyone who says
otherwise is selling something. What follows is not a guarantee. It is the
strongest honest version of the idea in this repository, built out far enough
to be attacked: a market with arithmetic behind it, a wedge with a working
product under it, a moat with a named mechanism, a model whose numbers
recompute, and a risk register with the conditions under which the whole thing
should be abandoned.

One thing is worth saying plainly at the outset, because it shapes everything
after it. **The original Chain Pulse framing - observability for onchain data
pipelines - is a good product and a small market.** Crypto data infrastructure
cannot support a company that raises billions. It is an excellent *wedge*:
acute pain, fast cycles, no incumbent. It is not the market. The market is the
general case that the chain feeds are a hard instance of, and the codebase has
been restructured so the general case is what is actually built.

## The claim

**Every company's production systems increasingly run on data they did not
produce and cannot verify. Nothing watches that boundary.**

Observability today covers two layers well and one not at all:

| Layer | Question it answers | Who owns it |
|---|---|---|
| Infrastructure | Is my service up and fast? | Datadog, New Relic, Grafana |
| Internal data | Is the table in my warehouse right? | Monte Carlo, Bigeye, Anomalo, dbt tests |
| **Inbound third-party data** | **Is what my vendor just sent me correct?** | **Nobody** |

The third layer is not a thinner version of the second. It is a different
problem with four properties that make existing tools structurally unable to
cover it:

1. **You cannot instrument the producer.** No agent on their host, no query
   logs, no lineage graph. You see responses and nothing else. Every technique
   that warehouse observability depends on is unavailable.
2. **The failure is semantic, not structural.** The API returns 200. The JSON
   parses. The schema mostly holds. The number is just wrong - a stale quote, a
   changed base currency, a silently reordered enum, a field that used to be a
   float and is now a string. Uptime monitoring sees a healthy endpoint.
3. **The blast radius is immediate and financial.** Vendor data feeds pricing,
   risk, settlement, eligibility, and fraud decisions - not dashboards. The
   error is realized as money before it is realized as a data-quality ticket.
4. **Warehouse checks find it too late.** A dbt test failing at 02:00 tells you
   about a trade booked at 14:30 the previous day. The check is in the wrong
   place: after the decision instead of before it.

The category is not "monitoring." It is **the contract layer between a data
producer and a data consumer who do not trust each other and have no shared
substrate for establishing what was actually delivered.**

## Why now

Three things changed, and only one of them is a trend line.

**Autonomous systems act on this data without a human in the loop.** This is
the structural change. Bad inbound data used to produce a wrong report that
somebody read before acting on it. It now produces a wrong action, at machine
speed, with no intervening human. The ratio of decisions to human reviews has
been climbing for a decade and is now climbing fast. Every marginal increase in
automation raises the cost of an unverified input, and lowers the odds that
anyone notices before the consequences land. A control plane that can *stop*
bad data was a nice-to-have when a person sat between the feed and the
decision. It is load-bearing when nobody does.

**Regulation created a budget line and a named owner.** The EU's Digital
Operational Resilience Act (Regulation 2022/2554) has applied to financial
entities since January 2025 and requires them to monitor and manage ICT
third-party risk, maintain a register of information on those providers, and
evidence it to supervisors. The UK's operational resilience regime reached full
compliance in March 2025 on a parallel track. Whatever one thinks of the
regimes, they convert "we should probably watch our vendor feeds" from an
engineering preference into an obligation with an accountable executive and a
line item. *(This is a commercial observation, not legal advice - the specifics
of scope and applicability need counsel.)*

**The dependency count crossed a threshold.** Monitoring three vendor feeds by
hand is a Tuesday. Monitoring three hundred is not a staffing problem, it is an
impossible one, and the estate keeps growing. Past some number of dependencies
the only viable answer is declarative and automated.

## Why this compounds instead of plateauing

A monitoring tool is a feature. What makes this a company is that the value of
each customer's data rises with the number of other customers, and that effect
has a specific, non-hand-wavy mechanism.

**Stage 1 - Single player.** A customer declares contracts for their inbound
feeds. Interlock verifies them continuously and blocks bad data from reaching
production. Sold on incident pain and, in regulated segments, on evidence.
*This is what is built in this repository.*

**Stage 2 - Cross-customer corroboration.** When several customers watch the
same vendor, a question becomes answerable that no single customer can answer
alone: *is this my problem or theirs?* One customer seeing elevated latency
cannot distinguish a vendor degradation from their own network. Eleven
customers seeing it simultaneously can, instantly. The product stops reporting
symptoms and starts reporting causes - and it can tell a customer their vendor
is degrading before the vendor's own status page does. **No competitor can
bootstrap this; it requires density that only accrues with time.**

**Stage 3 - Two-sided.** Once the benchmark is authoritative, the vendor wants
in: to see what customers see, to contest findings with evidence, and to
publish verified reliability as a commercial asset. Data vendors compete on
exactly this and have no credible way to prove it today. Revenue now comes from
both sides of every relationship, and the vendor side has near-zero marginal
cost.

**Stage 4 - Settlement.** A tamper-evident record of what was delivered makes
SLA credits computable rather than argued. From there, data-failure risk
becomes underwritable. Revenue decouples from seats entirely.

This is the shape of companies that justify enormous capital: a utility that
first observes a flow, then arbitrates it, then monetizes it. It is the arc
Plaid and Stripe ran, and it is the reason to build the evidence ledger in
stage 1 even though stage 1 does not strictly need it.

## The part of this that is most likely to be wrong

**Stage 2's network effect requires density within a single vendor, not just
customer count.** A hundred customers spread across a hundred different vendors
produce no corroboration at all. Ten customers on the same market-data provider
produce a great deal.

This has a direct and unglamorous consequence that contradicts the usual
instinct: **go deep on one vendor category before going broad.** Own FX and
market data completely - every major provider, most of the serious consumers -
before touching healthcare claims. Horizontal expansion feels like growth and
actively destroys the thing that makes the company defensible.

If that trade-off is not made deliberately, this is a good monitoring tool with
a reasonable outcome and no moat. The strategy section treats it as the central
decision, because it is.
