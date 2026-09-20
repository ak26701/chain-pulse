# Moat

## The uncomfortable part first

**For the first two years there is no moat.** The product is a contract schema,
an assertion engine, and a circuit breaker. A competent team could rebuild this
repository in a quarter. Anyone claiming otherwise about a stage-1 monitoring
product is not being straight.

What exists early is a head start and a set of deliberate choices that decide
whether a moat is *available* later. The strategy is to survive on execution
speed while building the one asset that cannot be copied.

## What is not a moat

**The assertion engine.** Nine statistical rules. Genuinely not hard.

**The contract schema.** If it wins, it gets cloned, and a standard that others
implement is good for the category and worth very little to one company.

**The evidence ledger.** It is a hash chain. It takes an afternoon.

**Switching costs from configuration.** Real but modest. A customer with 300
contracts has an export problem, not a lock-in. Worth something at renewal;
worth nothing against a competitor with a migration tool.

**Being first.** Being early in a category with no incumbent means being alone
with an unproven hypothesis. It buys time, not protection.

## What is a moat

### Cross-customer corroboration

When several customers watch the same vendor, Interlock can answer a question
no single customer can: **is this my problem or theirs?**

One customer seeing elevated latency on a market-data feed cannot tell a vendor
degradation from their own network path. Eleven customers across three regions
and two clouds seeing it at the same second can, immediately — and the product
stops reporting symptoms and starts reporting causes.

This is defensible for a reason that is structural rather than clever: **it
requires density that only accrues with time.** A competitor with a better
engine and more funding still has one customer per vendor on day one, and their
product is strictly worse at the question customers care about most. The gap
widens as density grows.

The second-order effect is the real prize. Enough density makes the aggregate
**an authoritative reliability benchmark for the data vendor industry** — a
thing that does not currently exist, that vendors compete on, and that none of
them can produce about themselves credibly. That benchmark is the entry point
to the two-sided business, and it is a byproduct of doing stage 1 well in a
concentrated way.

### The corpus of real failures

Every incident across every customer is a labelled example of how vendor data
actually breaks. That corpus is the input to contract inference — watch a
source for a week, propose the assertions that would have caught what broke
elsewhere. Onboarding is the adoption bottleneck, so the company that can
propose a good contract in one click wins accounts it did not compete for.

Competitors start with an empty corpus, and it cannot be bought or scraped.

### Position in the critical path

A contract on a blocking gate is in the request path of a production system.
Removing it is a change-managed event with a risk review, not a procurement
decision. This is the most conventional moat of the three and the only one that
is real from day one of each account — which is exactly why "contracts under a
blocking gate" is the company's primary metric rather than a vanity one.

## The strategic consequence, stated as a rule

Cross-customer corroboration needs **density within a vendor**, not customers
in aggregate. A hundred customers across a hundred vendors produce nothing.

**The rule: win vendor categories, not logos.** Own FX and market data
completely — every major provider, most of the serious consumers — before
touching healthcare claims.

This is genuinely counterintuitive and will be argued against internally every
quarter, because horizontal expansion looks exactly like growth and produces
better logo slides. It is the single most important decision the company makes,
and the case against it is always the more comfortable one in the room.

A concrete test: given a choice between a $200k logo in a new vertical and a
$60k logo on a vendor where three customers are already monitored, **take the
$60k**. If that trade cannot be made repeatedly and defended to the board,
there is no moat and this is a good monitoring company with a normal outcome.

## What breaks the moat

**A hyperscaler bundles it.** AWS or Datadog ships adequate inbound-data
verification free. Mitigation is thin: be deeply enough embedded in regulated
critical paths that "adequate and free" is not a substitute for "evidence-grade
and specific," and own the vendor side, which a platform vendor is structurally
poorly placed to sell.

**An open standard commoditizes contracts.** Likely, and mostly fine — adopt it
early and compete on the corroboration layer, which no standard provides.

**Density never materializes.** The most probable failure. It does not announce
itself; it arrives as a series of individually reasonable decisions to chase
the nearest deal. The countermeasure is making density a reported metric from
the first board meeting, so that drift is visible while it is still cheap to
correct.
