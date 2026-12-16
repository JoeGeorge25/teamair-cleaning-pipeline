#!/usr/bin/env python3
"""Turn walkthrough notes in GHL into a three-option cleaning bid, for the Contract Map autopilot.

A client contractor (or their crew) submits the GHL "Walkthrough Notes" form for a facility contact.
The form sets the wt_* fields and the tag `walkthrough-submitted`. This script, run on a schedule:
  1. finds contacts tagged `walkthrough-submitted` and not yet `bid-ready` or `bid-needs-review`,
  2. builds Good / Better / Best walkthrough files from the wt_* fields and the client's rates,
  3. prices them with estimate.py (same math as every other bid),
  4. writes the bid_* fields to the contact and tags it `bid-ready` (GHL then asks the owner to approve,
     or sends the bid itself in auto mode), or `bid-needs-review` when a sanity check fails.
Every walkthrough, estimate and field write is saved under pipeline/bids/<client>/ for audit.

Usage:
    python3 bid_engine.py --client pipeline/clients/<slug>.json [--dry-run]
    python3 bid_engine.py --client <file> --fields-json wt.json   # price one form offline, no GHL calls

Client file:
{
  "company": "Example Cleaning Co",
  "ghl_location_id": "...",
  "rates": {"wage": 15.0, "burden_pct": 20, "supplies_pct": 6, "equipment_pct": 3,
            "overhead_pct": 12, "target_margin_pct": 22},
  "periodic_prices": {"strip_wax_per_sqft": 0.35, "carpet_extraction_per_sqft": 0.20},   # optional
  "day_porter_minutes": 60                                                                  # optional
}
Rates must be the contractor's own (onboarding collects them). Never ship a client file with guessed rates.
"""
import argparse
import json
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from estimate import compute  # noqa: E402

# Typical production rates (sq ft per labor hour) from production-rates.md: (easy, typical, dense)
RATES = {
    "office": (4500, 3500, 2500),
    "medical": (2200, 1800, 1200),
    "dental": (1800, 1400, 1000),
    "school": (3500, 3000, 2200),
    "warehouse": (10000, 8000, 6000),
    "retail": (4500, 3500, 2500),
    "gym": (3000, 2500, 1800),
    "church": (4000, 3000, 2000),
    "common-area": (5000, 4000, 3000),
}
LABEL = {"office": "office", "medical": "medical clinic", "dental": "dental office", "school": "school",
         "warehouse": "warehouse", "retail": "retail store", "gym": "fitness center", "church": "church",
         "common-area": "property common areas"}
DENSITY = {"easy": 0, "typical": 1, "dense": 2}
FIELD_KEYS = ["wt_building_type", "wt_total_sqft", "wt_hard_floor_pct", "wt_restroom_fixtures", "wt_breakrooms",
              "wt_visits_requested", "wt_density", "wt_occupied", "wt_notes"]


def fail(msg):
    print(f"bid_engine.py: {msg}", file=sys.stderr)
    sys.exit(2)


def as_num(v, name, lo, hi):
    try:
        x = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError(f"{name} is not a number: {v!r}")
    if not lo <= x <= hi:
        raise ValueError(f"{name} = {x:g} is outside {lo:g}-{hi:g}")
    return x


def walkthroughs(wt, client, facility):
    """Build the three walkthrough dicts. Raises ValueError on bad form input."""
    btype = str(wt.get("wt_building_type", "")).strip().lower().replace(" ", "-")
    if btype not in RATES:
        raise ValueError(f"building type {btype!r} not one of {', '.join(RATES)}")
    sqft = as_num(wt.get("wt_total_sqft"), "total sq ft", 300, 300000)
    hard = as_num(wt.get("wt_hard_floor_pct", 50), "hard floor %", 0, 100) / 100
    fixtures = as_num(wt.get("wt_restroom_fixtures", 0), "restroom fixtures", 0, 500)
    breakrooms = as_num(wt.get("wt_breakrooms", 0), "breakrooms", 0, 50)
    visits = as_num(wt.get("wt_visits_requested", 5), "visits per week", 0.5, 7)
    dens = DENSITY.get(str(wt.get("wt_density", "typical")).strip().lower(), 1)
    occupied = str(wt.get("wt_occupied", "no")).strip().lower() in ("yes", "true", "1")

    rate = RATES[btype][dens] * (0.8 if occupied else 1.0)
    areas = []
    if sqft * (1 - hard) > 0:
        areas.append({"name": "Carpeted and general areas", "sqft": round(sqft * (1 - hard)), "rate_sqft_hr": round(rate)})
    if sqft * hard > 0:  # damp-mopped hard floors take about 15% longer
        areas.append({"name": "Hard floors (damp mop)", "sqft": round(sqft * hard), "rate_sqft_hr": round(rate / 1.15)})
    base = {
        "rates": client["rates"],
        "areas": areas,
        "fixtures": [{"name": "Restroom fixtures", "count": fixtures, "minutes_each": 2.5}] if fixtures else [],
        "tasks": [{"name": "Trash and recycling", "minutes": round(sqft / 2500 * 6, 1)}]
                 + ([{"name": "Breakrooms", "minutes": 20 * breakrooms}] if breakrooms else []),
    }
    pp = {"strip_wax_per_sqft": 0.35, "carpet_extraction_per_sqft": 0.20, **client.get("periodic_prices", {})}
    good_visits = max(1.0, visits - 2) if visits >= 3 else max(0.5, visits / 2)
    best_extra = []
    if sqft * hard >= 500:
        best_extra.append({"name": "Hard-floor strip & wax", "sqft": round(sqft * hard),
                           "price_per_sqft": pp["strip_wax_per_sqft"], "times_per_year": 4})
    if sqft * (1 - hard) >= 500:
        best_extra.append({"name": "Carpet extraction", "sqft": round(sqft * (1 - hard)),
                           "price_per_sqft": pp["carpet_extraction_per_sqft"], "times_per_year": 2})
    porter = client.get("day_porter_minutes", 60)
    opts = {
        "good": {**base, "facility": f"{facility} (Good)", "visits_per_week": good_visits},
        "better": {**base, "facility": f"{facility} (Better)", "visits_per_week": visits},
        "best": {**base, "facility": f"{facility} (Best)", "visits_per_week": visits,
                 "tasks": base["tasks"] + [{"name": "Day porter", "minutes": porter}], "periodic": best_extra},
    }
    meta = {"btype": btype, "sqft": sqft, "visits": visits, "good_visits": good_visits,
            "porter": porter, "best_extra": [p["name"] for p in best_extra]}
    return opts, meta


def money(x):
    return f"${x:,.0f}"


def visits_text(v):
    return {0.5: "every other week", 1: "once a week", 7: "7 nights a week"}.get(v, f"{v:g} nights a week")


def price_bid(wt, client, facility):
    """Return (fields, results, problems). problems non-empty means a person must review before it is sent."""
    opts, m = walkthroughs(wt, client, facility)
    res = {k: compute(v) for k, v in opts.items()}
    problems = []
    wage = float(client["rates"]["wage"])
    for k, r in res.items():
        mult = r["effective_rate_per_labor_hour"] / wage
        if not 1.6 <= mult <= 2.6:
            problems.append(f"{k}: billed rate {mult:.2f}x wage, outside 1.6-2.6x")
    if m["btype"] == "office":
        psf = res["better"]["monthly_price"] / m["sqft"] * 5 / max(m["visits"], 0.5)
        if not 0.08 <= psf <= 0.40:
            problems.append(f"office price ${psf:.3f}/sq ft/month at 5x/week, outside $0.08-0.40")
    if str(wt.get("wt_notes", "")).strip():
        problems.append("walkthrough notes present: a person should check they are reflected")
    per_job = "; ".join(f"{q['name'].lower()} {q['times_per_year']:g}x a year at ${q['price_each']:,.0f} each"
                        for q in res["best"]["periodic_services"])
    extras = f"Better plus a day porter ({m['porter']:g} min per visit)" + (f"; periodic work billed per job: {per_job}" if per_job else "")
    fields = {
        "bid_client_name": facility,
        "bid_building_type": LABEL[m["btype"]],
        "bid_sqft": round(m["sqft"]),
        "bid_visits_per_week": m["visits"],
        "bid_monthly_total": round(res["better"]["monthly_price"]),
        "bid_annual_total": round(res["better"]["annual_contract_value"]),
        "bid_good_monthly": money(res["good"]["monthly_price"]),
        "bid_good_schedule": visits_text(m["good_visits"]),
        "bid_better_monthly": money(res["better"]["monthly_price"]),
        "bid_better_schedule": visits_text(m["visits"]),
        "bid_best_monthly": money(res["best"]["monthly_price"]),
        "bid_best_extras": extras,
        "bid_job_summary": (f"{LABEL[m['btype']].capitalize()}, {m['sqft']:,.0f} sq ft, "
                            f"{visits_text(m['visits'])}, about {res['better']['hours_per_visit']:g} labor hours per visit"),
        "bid_owner_margin_note": (f"Better: ${res['better']['gross_profit_per_month']:,.0f}/month gross profit, "
                                  f"{res['better']['effective_rate_per_labor_hour'] / wage:.2f}x wage"),
    }
    return fields, res, problems


# ---------------- GHL ----------------

def ghl():
    from ghl_opportunity import call
    return call


def field_ids(call, loc):
    r = call("GET", f"/locations/{loc}/customFields")
    return {f["fieldKey"].split(".", 1)[1]: f["id"] for f in r.get("customFields", [])}


def pending(call, loc):
    out, page = [], 1
    while True:
        r = call("POST", "/contacts/search", {"locationId": loc, "page": page, "pageLimit": 100,
                                              "filters": [{"field": "tags", "operator": "contains", "value": ["walkthrough-submitted"]}]})
        cs = r.get("contacts", [])
        out += [c for c in cs if not {"bid-ready", "bid-needs-review", "bid-sent"} & set(c.get("tags", []))]
        if len(cs) < 100:
            return out
        page += 1


def run(client_path, dry):
    client = json.load(open(client_path))
    for k in ("wage", "burden_pct", "overhead_pct", "target_margin_pct"):
        if k not in client.get("rates", {}):
            fail(f"client file missing rates.{k}; collect the contractor's own rates first")
    slug = os.path.splitext(os.path.basename(client_path))[0]
    outdir = os.path.join("pipeline", "bids", slug)
    os.makedirs(outdir, exist_ok=True)
    call, loc = ghl(), client["ghl_location_id"]
    ids = field_ids(call, loc)
    missing = [k for k in FIELD_KEYS + ["bid_good_monthly", "bid_best_monthly", "bid_ready_date"] if k not in ids]
    if missing:
        fail(f"GHL custom fields missing in {loc}: {', '.join(missing)} (run --setup-fields)")
    inv = {v: k for k, v in ids.items()}
    report = []
    for c in pending(call, loc):
        wt = {inv[f["id"]]: f.get("value") for f in c.get("customFields", []) if f.get("id") in inv}
        facility = (wt.get("bid_client_name") or c.get("companyName") or "").strip() or "your facility"
        try:
            fields, res, problems = price_bid(wt, client, facility)
        except ValueError as e:
            fields, res, problems = {}, {}, [f"form input: {e}"]
        tag = "bid-needs-review" if problems else "bid-ready"
        fields["bid_ready_date"] = date.today().isoformat()
        if problems:
            fields["bid_review_reason"] = "; ".join(problems)[:500]
        rec = {"contact_id": c["id"], "facility": facility, "walkthrough": wt, "estimates": res,
               "fields": fields, "tag": tag, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}
        json.dump(rec, open(os.path.join(outdir, f"{c['id']}.json"), "w"), indent=2)
        report.append({"contact": c["id"], "facility": facility, "tag": tag, "problems": problems,
                       "better_monthly": fields.get("bid_monthly_total")})
        if dry:
            continue
        body = {"customFields": [{"id": ids[k], "field_value": v} for k, v in fields.items() if k in ids]}
        call("PUT", f"/contacts/{c['id']}", body)          # fields first ...
        call("POST", f"/contacts/{c['id']}/tags", {"tags": [tag]})   # ... then the tag that starts GHL
    print(json.dumps({"client": slug, "dry_run": dry, "bids": report}, indent=2))


FIELDS_TO_CREATE = [
    ("wt_building_type", "Walkthrough: building type", "SINGLE_OPTIONS", list(RATES)),
    ("wt_total_sqft", "Walkthrough: total sq ft", "NUMERICAL", None),
    ("wt_hard_floor_pct", "Walkthrough: hard floor %", "NUMERICAL", None),
    ("wt_restroom_fixtures", "Walkthrough: restroom fixtures (toilets, urinals, sinks)", "NUMERICAL", None),
    ("wt_breakrooms", "Walkthrough: breakrooms", "NUMERICAL", None),
    ("wt_visits_requested", "Walkthrough: visits per week requested", "NUMERICAL", None),
    ("wt_density", "Walkthrough: density", "SINGLE_OPTIONS", ["easy", "typical", "dense"]),
    ("wt_occupied", "Walkthrough: cleaned while occupied", "SINGLE_OPTIONS", ["no", "yes"]),
    ("wt_notes", "Walkthrough: notes", "LARGE_TEXT", None),
    ("bid_good_monthly", "Bid: Good monthly", "TEXT", None),
    ("bid_good_schedule", "Bid: Good schedule", "TEXT", None),
    ("bid_better_monthly", "Bid: Better monthly", "TEXT", None),
    ("bid_better_schedule", "Bid: Better schedule", "TEXT", None),
    ("bid_best_monthly", "Bid: Best monthly", "TEXT", None),
    ("bid_best_extras", "Bid: Best extras", "TEXT", None),
    ("bid_owner_margin_note", "Bid: owner margin note (internal)", "TEXT", None),
    ("bid_ready_date", "Bid: ready date", "TEXT", None),
    ("bid_review_reason", "Bid: review reason (internal)", "LARGE_TEXT", None),
]


def setup_fields(loc):
    call = ghl()
    have = field_ids(call, loc)
    for key, name, dt, opts in FIELDS_TO_CREATE:
        if key in have:
            print(f"exists  {key}")
            continue
        body = {"name": name, "dataType": dt, "model": "contact", "fieldKey": key}
        if opts:
            body["options"] = opts
        r = call("POST", f"/locations/{loc}/customFields", body)
        got = r.get("customField", r).get("fieldKey", "")
        print(f"created {key} -> {got}")
        if got != f"contact.{key}":
            print(f"  WARNING: GHL named it {got}; rename the field so its key is contact.{key}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", help="pipeline/clients/<slug>.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fields-json", help="price one walkthrough offline from a JSON of wt_* values")
    ap.add_argument("--setup-fields", metavar="LOCATION_ID", help="create the wt_* and bid_* fields in a GHL location")
    a = ap.parse_args()
    if a.setup_fields:
        return setup_fields(a.setup_fields)
    if not a.client:
        fail("--client is required")
    if a.fields_json:
        wt = json.load(open(a.fields_json))
        try:
            fields, res, problems = price_bid(wt, json.load(open(a.client)), wt.get("bid_client_name", "Test facility"))
        except ValueError as e:
            fail(f"form input: {e}")
        print(json.dumps({"fields": fields, "problems": problems,
                          "hours_per_visit": {k: r["hours_per_visit"] for k, r in res.items()}}, indent=2))
        return
    run(a.client, a.dry_run)


if __name__ == "__main__":
    main()
