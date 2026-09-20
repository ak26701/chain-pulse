# Fundraising

## What "raise billions" actually requires

The plan in `model/saas_model.py` raises **$173M across three rounds** on top
of a seed, and reaches $195M ARR in year six. That is a company worth roughly
$2–3B at infrastructure multiples. It is a very good outcome and it is not the
outcome the brief asked for.

The gap is worth naming precisely rather than papering over, because it is the
first thing a serious investor will find:

- **$173M is the plan.** It is what the modelled S&M motion costs to fund.
- **Raising billions cumulatively** requires either a much larger revenue base
  than per-contract pricing supports, or growth fast enough that capital is
  consumed faster than revenue offsets it.
- Only the **vendor side** (stage 3) and **settlement** (stage 4) break past
  that ceiling, and neither is modelled, because projecting revenue from an
  unbuilt two-sided business is how plans start lying.

So the honest position for a first conversation is this: **this is a plan for a
multi-billion-dollar company with a credible, unmodelled path to something
larger — and that path is conditional on a network effect that has to be earned
in years two and three, not asserted in a deck.** Investors who fund
category-defining infrastructure are used to that shape. They are not used to,
and will not reward, a model that pretends stage 4 is a forecast.

## Round sequence

The model derives this from burn, not from fashion.

| | Raise | Entering ARR | Buys |
|---|---:|---:|---|
| Seed (pre-plan) | $4–6M | $0 | The team, the engine, 6–10 design partners |
| Year 1 | $16M | $0 → $948k | The first repeatable segment |
| Year 3 | $61M | $4.8M → $16.4M | The regulated motion and vendor density |
| Year 5 | $96M | $44M → $98.4M | Scale, and the vendor-side product |

### Seed — what it has to prove

That inbound-data verification catches things the customer's existing stack
does not, in production, on real vendors.

**Milestones:** 6–10 design partners live. A written library of caught
incidents with the assertion that fired and the downstream consequence avoided.
At least three customers with a contract on a *blocking* gate, because advisory
deployments do not prove the product is load-bearing.

**The one that matters:** a named customer who says on a call that Interlock
caught something they would have missed. Everything else is table stakes.

### Year 1 — $16M

**Proves:** the motion repeats in one segment without founder-led selling.

**Milestones:** ~$1M ARR. 25+ paying customers. NRR above 115% on the first
cohorts. Median contracts-per-customer growing quarter over quarter — the
leading indicator for the whole expansion thesis. SOC 2 Type I.

**What kills it:** land deals that never expand. If customers sit on their
initial three contracts for three quarters, the 120-contract assumption in the
market model is wrong and so is the business.

### Year 3 — $61M

**Proves:** regulated buyers sign, and cross-customer density is real.

**Milestones:** ~$16M ARR. 3+ anchor logos. SOC 2 Type II. **Five or more
customers on the same vendor for at least three vendors** — the first evidence
stage 2 is achievable. First corroboration feature shipped, even crudely.

**What kills it:** density that never materialises because the company chased
the nearest deals. This failure does not announce itself; it arrives as a
series of individually reasonable decisions, which is why density belongs on
the board deck from the first meeting.

### Year 5 — $96M

**Proves:** the benchmark is authoritative and the second side will pay.

**Milestones:** ~$98M ARR. Anchor NRR at or above 130%. A first vendor-side
contract signed. Evidence export cited in a customer's regulatory filing or
audit response — the cleanest possible proof the compliance thesis holds.

## The three objections, and honest answers

**"Datadog ships this next year."**

They could. The defence is not technical. It is that their buyer is the
platform team and this buyer is the risk owner; that semantic verification of
an uninstrumentable source needs a contract abstraction they do not have; and
that the corroboration asset requires density they would have to accumulate
from zero even with their distribution. That is a real but time-boxed defence —
roughly the two to three years it takes to build density. If it takes four,
this argument loses.

**"This is a feature, not a company."**

True of stage 1 and worth conceding immediately rather than arguing. The
company is stages 2 through 4, and the case rests on the mechanism being
specific: corroboration requires per-vendor density, density produces an
authoritative benchmark, the benchmark opens the vendor side, the ledger makes
settlement computable. If that chain is not convincing, the objection stands
and the honest response is that this is a $300M company, not a $10B one.

**"Crypto is not a market."**

Correct, and it is not the market. It is the beachhead: acute pain, no
incumbent, week-long cycles, and institutional entrants who arrive with Tier 1
compliance expectations and no Tier 1 tooling. The FX contract in this
repository exists to make the general case demonstrable in the same demo, with
no code written. If a partner leaves the meeting thinking this is a crypto
company, the meeting was run wrong.

## What to send, and what to demo

Send: `docs/00-thesis.md`, this file, and the repository.

Demo: `tools/mock_source.py`. Break a live feed and show the *consumer code*
declining to run. Twenty seconds, no slides. Then open a contract file and say
that onboarding the next vendor is that file, which is the moment the market
size becomes intuitive rather than asserted.

Do not lead with the ledger. It is the most interesting engineering here and
the least interesting thing to a buyer until they are already convinced — at
which point it answers the audit question in one sentence and closes the deal.
