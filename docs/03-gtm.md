# Go to market

## Who signs

Three buyers with genuinely different economics — not three price points on one
motion. The model in `model/saas_model.py` treats them separately because
blending them hides the fact that only one of them is financeable at scale.

| | Anchor | Mid-market | Platform |
|---|---|---|---|
| Who | Large regulated institutions | Fintech / insurtech / healthtech | Any team with vendor deps |
| Signer | Head of Operational Risk, CDO | VP Engineering, Head of Data | An engineer with a card |
| Trigger | Audit finding, regulatory deadline | An incident, three weeks ago | Evaluating after a bad week |
| Cycle | 6–9 months | 6–10 weeks | Same day |
| Land ACV | $240k | $48k | $9k |
| CAC | $420k | $75k | $7k |
| NRR | 135% | 122% | 108% |

The anchor segment carries the company and cannot start it — a nine-month cycle
with no reference customers is not a plan. The platform tier is not really a
revenue line for years; it is the funnel and, more importantly, the source of
**vendor density**, which is the input to the moat.

## The wedge sale

The reliable opening is not "you should monitor your vendors." It is a specific
failure the buyer already had and could not explain.

The demo that works is `tools/mock_source.py`. Not slides — break a live feed in
front of them:

```bash
python3 tools/mock_source.py --port 8099          # a plausible pricing vendor
python3 main.py --only demo-mock-pricing          # the engine
python3 dashboard/server.py                       # the dashboard

curl "http://127.0.0.1:8099/control?fault=retype"   # price becomes a string
```

Within one poll the assertion fires, the gate closes, and the guarded consumer
block stops executing. The buyer's own version of that incident took them a
day and a half to find. **The demo is not that the dashboard turned red. It is
that the code downstream did not run.** That is the difference between what
they already have and what is being sold.

Then, second meeting: point at the FX contract and note the engine has no idea
what foreign exchange is. The chain demo establishes that the hard case works;
the FX file establishes that onboarding the other 118 dependencies is an
afternoon, not a project.

## Land and expand

Land on three to ten contracts — the ones that already hurt. Expand across the
estate. The whole per-customer growth story is moving from ten contracts to a
hundred inside accounts that already bought, which is why NRR is the metric
that matters and logo count mostly is not.

The expansion path is unusually mechanical, which is the best thing about this
business commercially:

1. **Onboard adjacent feeds owned by the same team.** No new budget, no new
   champion.
2. **Cross to the next team.** The vendor register the compliance function
   already maintains is a literal list of what to sell next — and in regulated
   firms it exists, is current, and is obtainable.
3. **Raise the tier.** Advisory to `block_on_crit` is the moment the product
   becomes load-bearing and effectively impossible to remove. Never sell this
   on day one; nobody puts a circuit breaker in front of production for a
   vendor they have not watched you monitor for a quarter.

Step 3 is the retention story. A dashboard gets cancelled in a cost review. A
circuit breaker in the settlement path does not.

## Pricing

**Platform fee + per monitored contract, tiered by volume, with a floor.**

| Tier | Contracts | $/contract/mo | Includes |
|---|---|---|---|
| Team | 1–10 | $250 | Advisory gate, 90-day history |
| Business | 11–75 | $200 | Blocking gate, SSO, 1-year history |
| Enterprise | 76+ | $150 | Evidence export, private deployment, 7-year retention |

Why per-contract and not per-seat or per-event:

- **It is the unit the customer already thinks in.** They have a vendor
  register. They can count.
- **It grows with delivered value.** Every new contract is a dependency that
  was previously unwatched.
- **It does not punish the behavior the product wants.** Per-event pricing
  makes customers poll less often, which directly degrades detection. Any
  pricing model that penalizes verification frequency is the wrong model.

The volume discount is deliberately steep. The strategic objective is estate
coverage, and the 100th contract genuinely costs almost nothing to serve.

Two things are *not* priced per contract: **evidence export and retention**,
which is what the regulated buyer is actually buying and should be an
enterprise line item; and eventually the **vendor side**, which is a different
product sold to a different party.

## Sequencing

**Year 1 — earn the right.** Six to ten design partners in digital-asset
infrastructure and one adjacent FX or market-data consumer. Free or nominal,
in exchange for access to real incidents. The deliverable is not revenue, it is
a library of real failures and three referenceable customers who will say "it
caught something we missed."

**Year 2 — one segment, properly.** FX and market data, with the deliberate
goal of **density within vendors** rather than logo count. Ten customers on the
same five providers is worth more than forty customers spread across ninety.
This is the year the company either sets up the moat or quietly forfeits it,
and it will not feel like the right trade at the time — breadth always looks
like growth.

**Year 3 — the regulated motion.** Anchor accounts, a named enterprise team,
SOC 2 Type II, evidence export as a product surface. Sell against the
third-party risk obligation, referencing the segment already owned.

**Year 4+ — adjacent verticals and the vendor side.** Healthcare claims,
insurance, logistics. Each entered the same way: density first.

## The metric that decides everything

Not ARR. Not logos. **Contracts under a blocking gate.**

A contract on `advisory` is a dashboard the customer can cancel. A contract on
`block_on_crit` is in the critical path of a production system, and it is the
only number that predicts retention, expansion, and whether the product is
actually load-bearing. It should be on the board slide every quarter, ahead of
revenue.

The second metric is **vendor density** — customers per monitored vendor. It is
the leading indicator for stage 2 and it is the number that will be most
tempting to ignore, because it goes down every time the company does something
that feels like growth.
