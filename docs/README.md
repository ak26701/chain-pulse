# The venture case

Written to be attacked. Read in order, or skip to the one you want to argue
with.

| | |
|---|---|
| [00 — Thesis](00-thesis.md) | The claim, why now, why it compounds, and the part most likely to be wrong |
| [01 — Market](01-market.md) | Bottom-up sizing, why incumbents have not taken it, the beachhead |
| [02 — Product](02-product.md) | What is built, what is not, and the two design decisions found by breaking things |
| [03 — Go to market](03-gtm.md) | Buyers, the wedge demo, pricing, and the metric that decides everything |
| [04 — Moat](04-moat.md) | Why there is no moat for two years, and the one asset that cannot be copied |
| [05 — Financial model](05-financial-model.md) | Output of `model/saas_model.py`, and the assumptions that were wrong first time |
| [06 — Fundraising](06-fundraising.md) | Round sequence, milestones, and honest answers to the three objections |
| [07 — Risks](07-risks.md) | Eight risks, each with a condition that would falsify the thesis |

## The short version

Every company's production systems run on data they did not produce and cannot
verify. Infrastructure observability watches systems you control; warehouse
observability watches data at rest that you own. **Nothing watches the
boundary** — and that is where the data feeding pricing, settlement and
eligibility decisions comes from.

Interlock makes that boundary a declared contract, verifies it continuously,
commits every verdict to a tamper-evident ledger, and **stops bad data reaching
consumers** rather than reporting on it afterwards.

The wedge is onchain and market data, where the pain is acute and nobody is
defending the account. The moat is cross-customer corroboration, which requires
density within a vendor and therefore dictates a counterintuitive strategy: win
vendor categories, not logos.

**The base case is a $2–3B company on $173M raised. The generational outcome is
real, conditional, and deliberately not in the model.**
