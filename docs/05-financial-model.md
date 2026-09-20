# Financial model

Every number here is produced by `model/saas_model.py`. Change an assumption at
the top of that file and rerun; nothing below is typed in by hand.

```bash
python3 model/saas_model.py                                  # base case
python3 model/saas_model.py --case bear --case base --case bull
python3 model/saas_model.py --json                           # for a spreadsheet
```

Year 1 is the first year of a real commercial motion, which assumes a seed is
already raised and design partners are live.

## Base case

```
========================================================================================================
  BASE CASE  (year 1 = first year of commercial motion)
========================================================================================================
                                    Y1          Y2          Y3          Y4          Y5          Y6
--------------------------------------------------------------------------------------------------
Ending ARR                        948k        4.8M       16.4M       44.0M       98.4M      194.7M
  anchor                          480k        2.2M        7.1M       19.1M       43.3M       87.5M
  midmarket                       288k        1.6M        5.7M       15.3M       33.8M       65.7M
  platform                        180k        1.0M        3.6M        9.6M       21.3M       41.4M
Net new ARR                       948k        3.9M       11.6M       27.5M       54.4M       96.3M
Revenue (recognized)              474k        2.9M       10.6M       30.2M       71.2M      146.5M
Gross profit                      341k        2.2M        8.3M       24.2M       57.7M      120.2M
S&M                               1.8M        6.3M       17.0M       37.4M       68.4M      111.2M
R&D                               1.4M        3.2M        6.9M       12.7M       19.6M       27.6M
G&A                               900k        900k        1.7M        4.8M       11.4M       23.4M
Operating income                 -3.8M       -8.2M      -17.3M      -30.7M      -41.7M      -42.1M
Cumulative cash burned            3.8M       12.0M       29.3M       60.1M      101.7M      143.8M

New logos (total)                   28         121         336         734       1,320       2,095
Customers (cumulative)              28         149         485       1,219       2,539       4,634
Blended NRR                        n/a        126%        125%        125%        125%        125%
CAC payback (months)                25          22          20          19          18          16
Magic number                       n/a        2.11        1.85        1.62        1.46        1.41
Rule of 40                         n/m         n/m         105          83          77          77
Headcount                           18          35          69         121         184         258
ARR per head                       53k        138k        238k        363k        535k        755k

  Funding plan implied by this burn
  ------------------------------------------------------------
  Year 1: raise   16.0M entering at      0 ARR, exiting the year at   948k (funds through year 2)
  Year 3: raise   61.0M entering at   4.8M ARR, exiting the year at  16.4M (funds through year 4)
  Year 5: raise   96.0M entering at  44.0M ARR, exiting the year at  98.4M (funds through year 6)
  ------------------------------------------------------------
  Total raised across the plan: 173.0M (seed, raised before year 1, not included)

```

## What had to be corrected

The first version of this model produced a magic number above 4, a CAC payback
of under a year, and showed the company reaching $195M ARR having burned $18M
total. Those outputs were not good news — they were a signal that the customer
acquisition assumptions were wrong by roughly a factor of two.

They were corrected to enterprise-infrastructure reality: an anchor CAC of
~1.75× its ACV, a fixed S&M base for brand, field marketing and sales
leadership that does not attach to any individual deal, and a G&A rate that
reflects what SOC 2, external audit and regulated-buyer legal actually cost.
The revised model burns **$144M to reach $195M ARR**, which is an ordinary
number for this kind of company and a financeable one.

A model that flatters the business is worse than useless, because the
flattering version is the one that gets funded and then missed.

## The assumptions that actually matter

Ranked by how much the outcome moves when they are wrong:

**1. Net revenue retention (125% blended).** The single most important number.
The entire thesis is that customers land on ten contracts and grow to a
hundred, so NRR *is* the business. At 110% the company is ordinary; at 140% it
is exceptional and most of the funding plan becomes optional. Anchor NRR is set
at 135%, which is aggressive but defensible for a product whose expansion
motion is "onboard the next feed on a register the customer already maintains."

**2. Anchor CAC of $420k against a $240k ACV.** Implies ~27-month payback on
that segment alone. If regulated sales cycles run longer than modelled — and
they usually do — this is where the plan breaks first, and it breaks quietly,
showing up as a magic number decaying a year before anyone calls it a trend.

**3. Contracts per customer at maturity.** The market model assumes 120 for a
Tier 1 institution. Land deals are three to ten. Everything depends on the
expansion path being mechanical rather than a fresh sale each time.

**4. Gross margin reaching 82%.** Continuous verification is a real
infrastructure cost — polling thousands of contracts per customer per minute.
It starts at 72% and improves as volume amortizes the fixed plane. If inline
enforcement (a proxy in the request path) becomes the dominant deployment, this
number needs rebuilding from scratch; the cost structure is materially
different.

## Scenarios

| | Bear | Base | Bull |
|---|---:|---:|---:|
| Year 3 ARR | $7.9M | $16.4M | $27.3M |
| Year 6 ARR | $78.2M | $194.7M | $322.1M |
| Cumulative burn | $127.6M | $143.8M | $157.7M |
| Total raised | $156.0M | $173.0M | $186.5M |
| Year 6 magic number | 1.04 | 1.41 | 1.54 |

**Bear** assumes regulated buyers move at the speed regulated buyers actually
move and the self-serve motion never compounds. It is still a real company —
$78M ARR growing ~90% — but it does not justify the capital, and the right
response to tracking toward it is to raise less and grow into the market rather
than to spend into it.

**Bull** assumes a compliance deadline pulls demand forward and the
cross-customer benchmark starts closing deals on its own. Note that even here
total capital only rises ~8%: in this model growth is mostly self-funding at
the margin, because faster growth brings forward the revenue that offsets the
S&M creating it.

That insensitivity is the most useful thing the model says. **The capital
requirement is set by the shape of the S&M motion, not by how well it works.**
Which means the lever that matters is not raising more — it is CAC, and
specifically whether the product's failure demo shortens the evaluation.

## What this model does not do

- **No cohort-level churn.** NRR is applied as a single blended rate per
  segment. Real cohorts decay unevenly and the early ones decay worst.
- **No working capital or collections.** Annual prepay would materially improve
  the cash line; enterprise net-60 would worsen it.
- **No pricing evolution.** It holds the per-contract model flat for six years.
  In practice the vendor-side product and evidence/retention tiers arrive
  around year 4 and are not modelled at all — deliberately, since projecting
  revenue from an unbuilt two-sided business is how models start lying.
- **No competitive response.** A hyperscaler bundling this would hit CAC and
  pricing simultaneously, and nothing here reflects that.

Years 5 and 6 are a statement of what the unit economics would have to be, not
a forecast. Anyone treating them as one should be gently corrected.
