"""A driver-based operating model for Interlock.

    python3 model/saas_model.py            # the base case
    python3 model/saas_model.py --case bear --case base --case bull
    python3 model/saas_model.py --json     # machine-readable, for a spreadsheet

Every number in docs/05-financial-model.md comes out of this file. That is the
point of it existing: a plan whose numbers cannot be recomputed is a plan whose
assumptions cannot be argued with, and the assumptions are the only part worth
arguing about.

The model is deliberately simple - a segmented ARR roll-forward with driver-based
costs. It is precise, which is not the same as accurate: every output inherits
the uncertainty of the inputs at the top of this file, and the further right you
read, the less the figure means. Years 5 and 6 are a statement of ambition and
of what the unit economics would have to be, not a forecast.
"""

import argparse
import json
from dataclasses import asdict, dataclass, field

# --- Segment definitions ------------------------------------------------------
# Three buyers with genuinely different economics, not three price points.
#
#   anchor    Large regulated institutions (banks, insurers, market infrastructure,
#             large fintechs). Bought by a named risk or data-platform owner with a
#             regulatory obligation. Long cycle, high ACV, very sticky, expands by
#             onboarding more of the vendor estate.
#   midmarket Fintech, insurtech, healthtech, marketplace data teams. Bought by
#             engineering leadership after an incident. Faster cycle, real churn.
#   platform  Self-serve teams landing on a handful of contracts. Low ACV, high
#             churn, and the top of the funnel that feeds the other two.

SEGMENTS = ("anchor", "midmarket", "platform")

ACV_YEAR_1 = {"anchor": 240_000, "midmarket": 48_000, "platform": 9_000}
ACV_GROWTH = 0.05          # price and scope creep on newly landed logos

# Net revenue retention: expansion net of churn and downgrade, applied to the
# prior year's base. Anchors expand by adding contracts from a vendor estate
# that is already inventoried, which is the cheapest expansion motion there is.
NRR = {"anchor": 1.35, "midmarket": 1.22, "platform": 1.08}

# Fully loaded cost to acquire one new logo: the quota carrier and their ramp,
# the SE who runs the evaluation, attributable marketing, and the onboarding to
# first production gate. The anchor figure is ~1.75x its ACV, which is ordinary
# for a regulated enterprise infrastructure sale and implies a payback measured
# in years, not quarters. An earlier version of this model assumed roughly half
# these numbers and produced a magic number above 4 - a signal the assumptions
# were wrong, not that the business was extraordinary.
CAC = {"anchor": 420_000, "midmarket": 75_000, "platform": 7_000}

# The part of S&M that does not attach to a specific logo: brand, field
# marketing, sales leadership, enablement, RevOps. It scales with the size of
# the go-to-market organization, not with the deals it closed this quarter.
SM_BASE = [400_000, 1_200_000, 3_000_000, 7_000_000, 14_000_000, 24_000_000]

EXPANSION_COST_RATE = 0.25   # cost of a dollar of expansion ARR vs a new-logo dollar
LOADED_COST_PER_ENG = 230_000
GA_RATE = 0.16               # includes SOC 2, external audit, and regulated-buyer legal
GA_FLOOR = 900_000
TARGET_RUNWAY_MONTHS = 24

# Gross margin starts low: early usage-based verification runs on infrastructure
# that has not been optimized, and design-partner support is effectively
# professional services. It improves as volume amortizes the fixed plane.
GROSS_MARGIN = [0.72, 0.75, 0.78, 0.80, 0.81, 0.82]

ENGINEERS = [6, 14, 30, 55, 85, 120]

CASES = {
    "base": {
        "anchor":    [2, 6, 16, 34, 60, 95],
        "midmarket": [6, 25, 70, 150, 260, 400],
        "platform":  [20, 90, 250, 550, 1000, 1600],
    },
    # Bear: the regulated buyer moves at the speed regulated buyers actually move,
    # and the self-serve motion never compounds.
    "bear": {
        "anchor":    [1, 3, 7, 14, 24, 38],
        "midmarket": [4, 14, 34, 66, 105, 150],
        "platform":  [12, 45, 110, 210, 340, 500],
    },
    # Bull: a compliance deadline pulls demand forward and the cross-customer
    # benchmark starts closing deals on its own.
    "bull": {
        "anchor":    [3, 10, 28, 58, 100, 160],
        "midmarket": [9, 40, 115, 245, 420, 650],
        "platform":  [30, 150, 420, 900, 1650, 2600],
    },
}


@dataclass
class YearResult:
    year: int
    new_logos: dict = field(default_factory=dict)
    cumulative_logos: dict = field(default_factory=dict)
    ending_arr: dict = field(default_factory=dict)
    total_ending_arr: float = 0.0
    revenue: float = 0.0
    gross_profit: float = 0.0
    sales_and_marketing: float = 0.0
    research_and_development: float = 0.0
    general_and_admin: float = 0.0
    operating_income: float = 0.0
    headcount: int = 0
    blended_nrr: float = 0.0
    net_new_arr: float = 0.0
    cac_payback_months: float = 0.0
    magic_number: float = 0.0
    rule_of_40: float = 0.0
    arr_per_head: float = 0.0
    cumulative_cash_burned: float = 0.0


def run(case: str = "base", years: int = 6) -> list:
    logos = CASES[case]
    arr = {segment: 0.0 for segment in SEGMENTS}
    cumulative_logos = {segment: 0 for segment in SEGMENTS}
    cumulative_burn = 0.0
    prior_revenue = 0.0
    prior_sm = 0.0
    results = []

    for index in range(years):
        year = index + 1
        opening_arr = dict(arr)
        opening_total = sum(opening_arr.values())

        new_bookings = {}
        for segment in SEGMENTS:
            count = logos[segment][index]
            acv = ACV_YEAR_1[segment] * ((1 + ACV_GROWTH) ** index)
            new_bookings[segment] = count * acv
            cumulative_logos[segment] += count
            # Retained base expands at NRR; new logos land on top of it.
            arr[segment] = opening_arr[segment] * NRR[segment] + new_bookings[segment]

        ending_total = sum(arr.values())
        expansion_arr = sum(
            opening_arr[s] * NRR[s] - opening_arr[s] for s in SEGMENTS
        )

        # New logos land through the year rather than on 1 January, so recognized
        # revenue sits between the opening and closing ARR rather than at either.
        revenue = (opening_total + ending_total) / 2
        gross_profit = revenue * GROSS_MARGIN[index]

        new_logo_cost = sum(logos[s][index] * CAC[s] for s in SEGMENTS)
        sales_and_marketing = (
            new_logo_cost + max(expansion_arr, 0) * EXPANSION_COST_RATE + SM_BASE[index]
        )
        research_and_development = ENGINEERS[index] * LOADED_COST_PER_ENG
        general_and_admin = max(revenue * GA_RATE, GA_FLOOR)
        operating_income = (
            gross_profit - sales_and_marketing - research_and_development - general_and_admin
        )
        cumulative_burn += min(operating_income, 0)

        net_new_arr = ending_total - opening_total
        blended_nrr = (
            sum(opening_arr[s] * NRR[s] for s in SEGMENTS) / opening_total
            if opening_total else 0.0
        )
        # Payback on the new-logo dollar only: blending expansion in flatters it.
        first_year_gross_profit = sum(new_bookings.values()) * GROSS_MARGIN[index]
        cac_payback_months = (
            (new_logo_cost / first_year_gross_profit) * 12 if first_year_gross_profit else 0.0
        )
        # Magic number compares this year's net new ARR against the PRIOR year's
        # S&M, since that is the spend that produced it.
        magic_number = (net_new_arr / prior_sm) if prior_sm else 0.0
        growth_rate = ((revenue / prior_revenue) - 1) * 100 if prior_revenue else 0.0
        margin = (operating_income / revenue) * 100 if revenue else 0.0

        headcount = int(ENGINEERS[index] * 2.1) + 6

        results.append(YearResult(
            year=year,
            new_logos={s: logos[s][index] for s in SEGMENTS},
            cumulative_logos=dict(cumulative_logos),
            ending_arr={s: round(arr[s]) for s in SEGMENTS},
            total_ending_arr=round(ending_total),
            revenue=round(revenue),
            gross_profit=round(gross_profit),
            sales_and_marketing=round(sales_and_marketing),
            research_and_development=round(research_and_development),
            general_and_admin=round(general_and_admin),
            operating_income=round(operating_income),
            headcount=headcount,
            blended_nrr=round(blended_nrr, 3),
            net_new_arr=round(net_new_arr),
            cac_payback_months=round(cac_payback_months, 1),
            magic_number=round(magic_number, 2),
            rule_of_40=round(growth_rate + margin, 1),
            arr_per_head=round(ending_total / headcount),
            cumulative_cash_burned=round(-cumulative_burn),
        ))
        prior_revenue = revenue
        prior_sm = sales_and_marketing

    return results


def funding_plan(results: list) -> list:
    """Rounds sized to keep roughly TARGET_RUNWAY_MONTHS of runway ahead.

    A round is raised in any year that opens with less cash than that year's
    burn, and is sized to cover the next two years plus a 35% buffer. The point
    is not to predict the cap table - it is to show that the plan's burn is
    financeable, and to say what each round has to buy.

    Year 1 assumes a seed is already in the bank, so the first round this
    function reports is the one that funds the first real commercial year.
    """
    burns = [max(-r.operating_income, 0) for r in results]
    horizon = max(1, TARGET_RUNWAY_MONTHS // 12)
    plan, cash = [], 0.0
    for index, result in enumerate(results):
        if cash < burns[index]:
            need = sum(burns[index:index + horizon]) * 1.35 - cash
            if need > 0:
                amount = round(need / 1_000_000 * 2) / 2 * 1_000_000  # nearest $0.5M
                plan.append({
                    "year": result.year,
                    "raise": amount,
                    "opening_arr": results[index - 1].total_ending_arr if index else 0,
                    "exiting_arr": result.total_ending_arr,
                    "covers_through_year": min(index + horizon, len(results)),
                })
                cash += amount
        cash -= burns[index]
    return plan


def money(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:,.1f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:,.0f}k"
    return f"{value:,.0f}"


def render(case: str, results: list):
    print(f"\n{'=' * 104}\n  {case.upper()} CASE  (year 1 = first year of commercial motion)\n{'=' * 104}")
    rows = [
        ("Ending ARR", lambda r: money(r.total_ending_arr)),
        ("  anchor", lambda r: money(r.ending_arr["anchor"])),
        ("  midmarket", lambda r: money(r.ending_arr["midmarket"])),
        ("  platform", lambda r: money(r.ending_arr["platform"])),
        ("Net new ARR", lambda r: money(r.net_new_arr)),
        ("Revenue (recognized)", lambda r: money(r.revenue)),
        ("Gross profit", lambda r: money(r.gross_profit)),
        ("S&M", lambda r: money(r.sales_and_marketing)),
        ("R&D", lambda r: money(r.research_and_development)),
        ("G&A", lambda r: money(r.general_and_admin)),
        ("Operating income", lambda r: money(r.operating_income)),
        ("Cumulative cash burned", lambda r: money(r.cumulative_cash_burned)),
        ("", lambda r: ""),
        ("New logos (total)", lambda r: f"{sum(r.new_logos.values()):,}"),
        ("Customers (cumulative)", lambda r: f"{sum(r.cumulative_logos.values()):,}"),
        ("Blended NRR", lambda r: f"{r.blended_nrr:.0%}" if r.blended_nrr else "n/a"),
        ("CAC payback (months)", lambda r: f"{r.cac_payback_months:.0f}"),
        ("Magic number", lambda r: f"{r.magic_number:.2f}" if r.magic_number else "n/a"),
        # Growth off a sub-$5M base produces a Rule of 40 in the hundreds, which
        # measures the smallness of the denominator and nothing else.
        ("Rule of 40", lambda r: f"{r.rule_of_40:.0f}" if r.revenue > 5_000_000 else "n/m"),
        ("Headcount", lambda r: f"{r.headcount}"),
        ("ARR per head", lambda r: money(r.arr_per_head)),
    ]
    header = f"{'':26s}" + "".join(f"{'Y' + str(r.year):>12s}" for r in results)
    print(header)
    print("-" * len(header))
    for label, fn in rows:
        if not label:
            print()
            continue
        print(f"{label:26s}" + "".join(f"{fn(r):>12s}" for r in results))

    print("\n  Funding plan implied by this burn")
    print("  " + "-" * 60)
    for round_ in funding_plan(results):
        print(f"  Year {round_['year']}: raise {money(round_['raise']):>7s} "
              f"entering at {money(round_['opening_arr']):>6s} ARR, exiting the year at "
              f"{money(round_['exiting_arr']):>6s} "
              f"(funds through year {round_['covers_through_year']})")
    total = sum(r["raise"] for r in funding_plan(results))
    print(f"  {'-' * 60}\n  Total raised across the plan: {money(total)} "
          f"(seed, raised before year 1, not included)")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Interlock operating model")
    parser.add_argument("--case", action="append", choices=sorted(CASES), default=None)
    parser.add_argument("--years", type=int, default=6)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of tables")
    args = parser.parse_args(argv)
    cases = args.case or ["base"]

    if args.json:
        print(json.dumps({
            case: {
                "years": [asdict(r) for r in run(case, args.years)],
                "funding_plan": funding_plan(run(case, args.years)),
            }
            for case in cases
        }, indent=2))
        return 0

    for case in cases:
        render(case, run(case, args.years))
    print("\n  Every figure above is computed from the assumptions at the top of")
    print("  model/saas_model.py. Change one and rerun; nothing here is typed in by hand.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
