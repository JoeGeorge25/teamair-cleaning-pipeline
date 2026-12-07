#!/usr/bin/env python3
"""Commercial cleaning estimate calculator.

Reads a walkthrough JSON file and prints labor hours, cost build-up and price.
Deterministic math so bids are reproducible; the estimator agent supplies inputs.

Usage:
    python3 estimate.py walkthrough.json            # human-readable
    python3 estimate.py walkthrough.json --json     # machine-readable

Input shape (all money in the company's currency):
{
  "facility": "Acme Office Park, Bldg B",
  "visits_per_week": 5,
  "rates": {                       # from .claude/cleaning-pipeline.local.md
    "wage": 17.50,                 # base hourly wage
    "burden_pct": 22,              # payroll taxes, workers' comp, benefits
    "supplies_pct": 5,             # consumables as % of labor cost
    "equipment_pct": 3,            # equipment wear as % of labor cost
    "overhead_pct": 12,            # admin, insurance, vehicles, supervision
    "target_margin_pct": 20        # profit margin on price (not markup)
  },
  "areas": [
    {"name": "Open office", "sqft": 18000, "rate_sqft_hr": 3500},
    {"name": "Lobby & corridors", "sqft": 4000, "rate_sqft_hr": 4000}
  ],
  "fixtures": [
    {"name": "Restroom fixtures", "count": 24, "minutes_each": 2.5}
  ],
  "tasks": [
    {"name": "Trash & recycling pull", "minutes": 45},
    {"name": "Breakroom", "minutes": 20}
  ],
  "periodic": [                      # optional, billed per occurrence
    {"name": "Strip & wax VCT", "sqft": 3000, "price_per_sqft": 0.35, "times_per_year": 2}
  ]
}
"""
import json
import sys

WEEKS_PER_MONTH = 52 / 12


def fail(msg):
    print(f"estimate.py: {msg}", file=sys.stderr)
    sys.exit(2)


def num(obj, key, default=None, minimum=0.0):
    val = obj.get(key, default)
    if val is None:
        fail(f"missing required field '{key}' in {obj.get('name', 'input')}")
    try:
        val = float(val)
    except (TypeError, ValueError):
        fail(f"field '{key}' must be a number, got {val!r}")
    if val < minimum:
        fail(f"field '{key}' must be >= {minimum}, got {val}")
    return val


def compute(data):
    rates = data.get("rates") or fail("missing 'rates'")
    visits = num(data, "visits_per_week", minimum=0.1)
    wage = num(rates, "wage", minimum=0.01)
    burden = num(rates, "burden_pct", 0) / 100
    supplies = num(rates, "supplies_pct", 0) / 100
    equipment = num(rates, "equipment_pct", 0) / 100
    overhead = num(rates, "overhead_pct", 0) / 100
    margin = num(rates, "target_margin_pct", 0) / 100
    if margin >= 0.9:
        fail("target_margin_pct must be below 90")

    lines = []
    for a in data.get("areas", []):
        hrs = num(a, "sqft") / num(a, "rate_sqft_hr", minimum=1)
        lines.append((a.get("name", "area"), hrs))
    for f in data.get("fixtures", []):
        hrs = num(f, "count") * num(f, "minutes_each") / 60
        lines.append((f.get("name", "fixtures"), hrs))
    for t in data.get("tasks", []):
        lines.append((t.get("name", "task"), num(t, "minutes") / 60))
    if not lines:
        fail("no areas, fixtures or tasks given")

    hours_visit = sum(h for _, h in lines)
    loaded_wage = wage * (1 + burden)
    labor_visit = hours_visit * loaded_wage
    direct_visit = labor_visit * (1 + supplies + equipment)
    cost_visit = direct_visit * (1 + overhead)
    price_visit = cost_visit / (1 - margin)
    visits_month = visits * WEEKS_PER_MONTH

    periodic = []
    for p in data.get("periodic", []):
        each = num(p, "sqft") * num(p, "price_per_sqft")
        per_year = num(p, "times_per_year", 1)
        periodic.append({"name": p.get("name", "periodic"), "price_each": round(each, 2),
                         "times_per_year": per_year, "annual": round(each * per_year, 2)})

    monthly = price_visit * visits_month
    return {
        "facility": data.get("facility", ""),
        "line_hours": [{"name": n, "hours": round(h, 2)} for n, h in lines],
        "hours_per_visit": round(hours_visit, 2),
        "hours_per_month": round(hours_visit * visits_month, 1),
        "loaded_wage": round(loaded_wage, 2),
        "labor_cost_per_visit": round(labor_visit, 2),
        "total_cost_per_visit": round(cost_visit, 2),
        "price_per_visit": round(price_visit, 2),
        "visits_per_month": round(visits_month, 2),
        "monthly_price": round(monthly, 2),
        "annual_contract_value": round(monthly * 12 + sum(p["annual"] for p in periodic), 2),
        "effective_rate_per_labor_hour": round(price_visit / hours_visit, 2),
        "gross_profit_per_month": round((price_visit - cost_visit) * visits_month, 2),
        "periodic_services": periodic,
    }


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    if len(args) != 1:
        fail("usage: estimate.py walkthrough.json [--json]")
    try:
        with open(args[0]) as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read {args[0]}: {exc}")
    r = compute(data)
    if "--json" in sys.argv:
        print(json.dumps(r, indent=2))
        return
    print(f"Estimate: {r['facility']}")
    for l in r["line_hours"]:
        print(f"  {l['name']:<32} {l['hours']:>7.2f} h")
    print(f"  {'Hours per visit':<32} {r['hours_per_visit']:>7.2f} h")
    print(f"Loaded wage ${r['loaded_wage']}/h | cost/visit ${r['total_cost_per_visit']} | price/visit ${r['price_per_visit']}")
    print(f"Monthly: ${r['monthly_price']:,} ({r['visits_per_month']} visits, {r['hours_per_month']} h)")
    print(f"Gross profit/month: ${r['gross_profit_per_month']:,} | billed ${r['effective_rate_per_labor_hour']}/labor h")
    for p in r["periodic_services"]:
        print(f"Periodic: {p['name']} ${p['price_each']:,} x{p['times_per_year']}/yr")
    print(f"Annual contract value: ${r['annual_contract_value']:,}")


if __name__ == "__main__":
    main()
