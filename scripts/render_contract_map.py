#!/usr/bin/env python3
"""Render a Contract Map (HTML + PDF) in the TeamAir sample layout.

One layout for the public sample and for every real map, so they never drift.

Usage:
    python3 render_contract_map.py pipeline/contract-maps/<slug>.json \
        [--settings .claude/cleaning-pipeline.local.md] [--out-dir pipeline/contract-maps]

Writes <out-dir>/<slug>.html and <out-dir>/<slug>.pdf (sample: 2 pages; real map:
3 pages, the 25 facilities on pages 1-2 and the bid and plans on page 3), then prints a JSON line
with the paths, page count and the numbers shown.

Map file shape:
{
  "mode": "real",                      # "real" (named facilities) or "sample" (names hidden)
  "market": "Dallas",                  # title: "<market> Contract Map"
  "contractor": "Segur Cleaning",
  "contractor_description": "a 20-person commercial cleaner in Richardson, TX serving medical offices",
  "facilities": [                      # real: 25 rows; sample: the rows to show
    {"name": "Plano Family Medicine", "address": "1234 Main St, Plano, TX",
     "area": "Plano", "decision_maker": "Practice administrator", "why": "Exam rooms, 5-night need"}
  ],
  "total_facilities": 25,              # optional; defaults to the number of rows
  "bid": {
    "title": "Medical clinic, 6,500 sq ft, single floor.",
    "details": "Exam rooms 2,400 sq ft · waiting room 1,200 sq ft · 8 restroom fixtures",
    "recommended": "Better",
    "options": [                       # each walkthrough is an estimate.py input file
      {"label": "Good", "service": "3 nights a week", "walkthrough": "pipeline/estimates/<slug>-good.json"},
      {"label": "Better", "service": "5 nights a week", "walkthrough": "pipeline/estimates/<slug>-better.json"},
      {"label": "Best", "service": "5 nights + day porter + quarterly floors", "walkthrough": "pipeline/estimates/<slug>-best.json"}
    ]
  }
}
Relative walkthrough paths are read from the current directory, then from the map file's folder.
Every price comes from estimate.py; nothing is typed in by hand.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from estimate import compute  # noqa: E402  (same math as the estimator)

# Keep in step with skills/commercial-cleaning-ops/references/teamair-offer.md
PLANS = [
    ("Best for", ["5–20 employees", "Growing crews ready for 2+ new accounts a quarter",
                  "Teams systematising the whole operation"]),
    ("<b>New matched facilities contacted</b>", ["Up to 100 / month", "Up to 250 / month", "Up to 500 / month"]),
    ("<b>Verified outreach</b> from separate warmed inboxes", ["1 inbox", "2 inboxes", "4 inboxes"]),
    ("<b>Reply handling, pipeline, daily report</b>", ["✓", "✓", "✓"]),
    ("<b>Bid estimator</b>", ["✓", "✓", "✓"]),
    ("<b>Proposal generator</b>", ["—", "✓", "✓"]),
    ("<b>Monthly Contract Map</b>: 25 new facilities, held for you 90 days", ["Add-on $297/mo", "✓", "✓"]),
    ("<b>Onboarding pack, QA &amp; operations toolkit</b>", ["—", "—", "✓"]),
    ("<b>Monthly</b>", ["<b>$597</b>", "<b>$997</b>", "<b>$1,697</b>"]),
    ("<b>Setup (one time)</b>", ["$497", "$1,497", "$2,497"]),
]
STARTER_MONTHLY = 597

CSS = """
@page{size:Letter;margin:0.55in}
body{font-family:Helvetica,Arial,sans-serif;color:#1d2433;font-size:10pt;line-height:1.35;margin:0}
h1{font-size:22pt;margin:0;color:#0b3d6e}
.sub{color:#55607a;margin:4px 0 14px}
.badge{display:inline-block;background:#e8f1fb;color:#0b3d6e;border-radius:4px;padding:3px 8px;font-size:9pt;font-weight:bold;letter-spacing:.3px}
h2{font-size:12.5pt;color:#0b3d6e;border-bottom:2px solid #e3e8f0;padding-bottom:3px;margin:12px 0 6px}
table{border-collapse:collapse;width:100%;font-size:9.5pt}
table.fac.dense{font-size:8.3pt;line-height:1.22}
table.fac.dense td{padding:2.5px 5px}
th{background:#0b3d6e;color:#fff;text-align:left;padding:5px 6px;font-weight:600}
td{padding:4px 6px;border-bottom:1px solid #e3e8f0;vertical-align:top}
tr:nth-child(even) td{background:#f7f9fc}
.addr{color:#55607a;font-size:7.8pt}
tr{page-break-inside:avoid}
.steps{display:flex;gap:8px}
.step{flex:1;background:#f7f9fc;border-left:3px solid #0b3d6e;padding:6px 8px;font-size:9pt}
.step b{display:block;color:#0b3d6e}
.opt td:nth-child(4){font-weight:bold}
.rec td{background:#eaf6ee!important}
.note{font-size:8.5pt;color:#55607a}
.cta{margin-top:16px;background:#0b3d6e;color:#fff;padding:10px 14px;border-radius:6px}
.cta b{font-size:11.5pt}
.cta a{color:#fff;font-weight:bold}
.foot{margin-top:12px;font-size:8.5pt;color:#55607a;border-top:1px solid #e3e8f0;padding-top:6px}
.page2{page-break-before:always}
"""

STEPS = [
    ("1. Your niche", "We start from the buildings you already clean, taken from your website."),
    ("2. Right size", "Facilities with 11–200 staff, where a local manager picks the cleaner."),
    ("3. Your area", "Inside a short drive of your crews' existing routes."),
    ("4. Quality check", "Staffing firms, remote-only and out-of-area listings removed by hand."),
    ("5. The buyer", "The role that signs the cleaning contract at each facility."),
]


def fail(msg):
    print(f"render_contract_map.py: {msg}", file=sys.stderr)
    sys.exit(2)


def esc(v):
    return html.escape(str(v), quote=True)


def half_up(v):
    return int(v + 0.5)


def money(v):
    return f"${half_up(v):,}"


def read_settings(path):
    """Read simple `key: "value"` lines from the settings frontmatter."""
    out = {}
    if not path or not os.path.exists(path):
        return out
    for line in open(path, encoding="utf-8"):
        m = re.match(r'^([A-Za-z_]+):\s*"?(.*?)"?\s*(#.*)?$', line.rstrip("\n"))
        if m:
            out[m.group(1)] = m.group(2).strip().strip('"')
    return out


def load_walkthrough(path, base):
    for cand in (path, os.path.join(base, path)):
        if os.path.exists(cand):
            with open(cand, encoding="utf-8") as fh:
                return json.load(fh)
    fail(f"walkthrough not found: {path}")


def times_word(n):
    n = int(round(n))
    return {1: "once a year", 2: "twice a year", 4: "quarterly", 12: "monthly"}.get(n, f"{n}× a year")


def bid_section(bid, base):
    opts = bid.get("options") or fail("bid.options is empty")
    rec = bid.get("recommended")
    rows, results, rates = [], [], None
    for o in opts:
        data = load_walkthrough(o["walkthrough"], base)
        r = compute(data)
        rates = rates or data["rates"]
        if data["rates"] != rates:
            fail("all bid options must use the same rates")
        results.append((o, r))
        label = esc(o["label"]) + (" (recommended)" if o["label"] == rec else "")
        rows.append(
            f'<tr{" class=\"rec\"" if o["label"] == rec else ""}><td>{label}</td><td>{esc(o["service"])}</td>'
            f'<td>{r["hours_per_visit"]:.1f} h/visit · ~{half_up(r["hours_per_month"])} h/month</td>'
            f'<td>{money(r["monthly_price"])}</td><td>{money(r["annual_contract_value"])}</td></tr>')

    # Periodic-work note, generated from the walkthroughs.
    names = {}
    for o, r in results:
        for p in r["periodic_services"]:
            names.setdefault(p["name"], p["price_each"])
    note = ""
    if names:
        items = " and ".join(f"{esc(n[:1].lower() + n[1:] if n[1:2].islower() else n)} ({money(v)} each)"
                             for n, v in names.items())
        freq = {}
        for o, r in results:
            t = sorted({p["times_per_year"] for p in r["periodic_services"]})
            freq.setdefault(times_word(t[0]) if t else "not included", []).append(o["label"])
        if len(freq) == 1:
            when = next(iter(freq))
        else:
            when = "; ".join(f'{w} on {" and ".join(ls)}' for w, ls in freq.items())
        note = f"*Includes {items}: {when}. "
    note += (f"Assumptions: ${float(rates['wage']):.2f}/h wage, {rates['burden_pct']:g}% payroll burden, "
             f"{rates.get('supplies_pct', 0):g}% supplies, {rates.get('equipment_pct', 0):g}% equipment, "
             f"{rates.get('overhead_pct', 0):g}% overhead, {rates.get('target_margin_pct', 0):g}% target margin. "
             "Your bids use your own numbers.")

    rec_r = next((r for o, r in results if o["label"] == rec), results[len(results) // 2][1])
    gp = round(rec_r["gross_profit_per_month"] / 10) * 10
    # Range for the "covers Starter" note: cheapest option up to the recommended one.
    lows = sorted([min(r["monthly_price"] for _, r in results), rec_r["monthly_price"]])
    out = [
        "<h2>Sample priced bid</h2>",
        f'<p><b>{esc(bid.get("title", ""))}</b> {esc(bid.get("details", ""))}</p>',
        '<table class="opt"><tr><th>Option</th><th>Service</th><th>Labor</th><th>Monthly price</th><th>Annual value*</th></tr>',
        *rows, "</table>",
        f'<p class="note">{note}</p>',
        f"<p>Every bid shows its labor hours and margin: about <b>{money(gp)} gross profit a month</b> on the "
        "recommended option, so you know a contract is worth winning before you bid.</p>",
    ]
    numbers = {o["label"]: {"monthly": round(r["monthly_price"]), "annual": round(r["annual_contract_value"]),
                            "hours_per_month": r["hours_per_month"]} for o, r in results}
    return "\n".join(out), lows, numbers, gp


def build_html(m, settings, base):
    mode = m.get("mode", "real")
    if mode not in ("real", "sample"):
        fail("mode must be 'real' or 'sample'")
    sample = mode == "sample"
    fac = m.get("facilities") or fail("facilities is empty")
    total = int(m.get("total_facilities", len(fac)))
    if not sample:
        missing = [i + 1 for i, f in enumerate(fac) if not f.get("name") or not f.get("decision_maker")]
        if missing:
            fail(f"facility rows {missing} need a name and a decision_maker")
    market = m.get("market", "Dallas")
    sender = settings.get("sender_name", "")
    title = settings.get("sender_title", "")
    company = settings.get("company_name", "TeamAir AI")
    phone = settings.get("phone", "")
    address = settings.get("mailing_address", "")
    booking = settings.get("booking_link", "")

    rows = []
    for i, f in enumerate(fac, 1):
        name = esc(f.get("name", ""))
        if not sample and f.get("address"):
            name += f'<br><span class="addr">{esc(f["address"])}</span>'
        if not sample and f.get("source"):
            name += f'<br><span class="addr">Source: {esc(f["source"])}</span>'
        rows.append(f'<tr><td>{i}</td><td>{name}</td><td>{esc(f.get("area", ""))}</td>'
                    f'<td>{esc(f.get("decision_maker", ""))}</td><td>{esc(f.get("why", ""))}</td></tr>')
    dense = " dense" if len(fac) > 14 else ""
    shown = f" ({len(fac)} of {total} shown)" if len(fac) < total else f" ({total})"
    bid_html, lows, numbers, gp = bid_section(m["bid"], base)

    plans = ['<table><tr><th></th><th>Starter</th><th>Contract Engine</th><th>Full Lifecycle</th></tr>']
    for label, cells in PLANS:
        lab = label if label.startswith("<") else f"<b>{label}</b>"
        plans.append(f"<tr><td>{lab}</td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    plans.append("</table>")
    covers = (f"One account like the bid above, at about {money(lows[0])}–{money(lows[-1])} a month, "
              "covers Starter on its own." if lows[0] >= STARTER_MONTHLY else "")

    if sample:
        badge = "SAMPLE · FOR ILLUSTRATION"
        prepared = f"Prepared for: <b>{esc(m['contractor'])}</b>, {esc(m.get('contractor_description', ''))}"
        fac_note = ('<p class="note">In your real map every facility is named, with its address and the '
                    "decision-maker's title. Facility names are hidden in this sample.</p>")
        cta = ("<b>Want the real map for your company?</b><br>Reply to my email with \"map\". I'll build your "
               f"{esc(market)} Contract Map with {total} named facilities and send it over free, with no obligation.")
        disclaimer = "This sample is for illustration. Prices are examples based on typical North Texas costs, not a quote."
    else:
        badge = f"PREPARED FOR {esc(m['contractor']).upper()}"
        prepared = (f"Prepared for: <b>{esc(m['contractor'])}</b>"
                    + (f", {esc(m['contractor_description'])}" if m.get("contractor_description") else ""))
        fac_note = ('<p class="note">Decision-maker titles are the role that usually signs the cleaning contract '
                    "at each facility; we confirm names before outreach.</p>")
        link = f'<br>Book a 20-minute walkthrough: <a href="{esc(booking)}">{esc(booking)}</a>' if booking else ""
        cta = ("<b>Want these facilities contacted for you?</b><br>On a 20-minute call we pick the 3 best fits, "
               f"price one of your real buildings with your own wage and margin, and show how outreach runs.{link}")
        disclaimer = ("The sample bid uses typical North Texas costs, not your numbers; it is an example, not a quote. "
                      "Facility details come from public sources.")

    foot = " · ".join(x for x in [f"{esc(sender)}, {esc(title)}, {esc(company)}" if sender else esc(company),
                                   esc(phone), esc(address)] if x)
    steps = "".join(f'<div class="step"><b>{a}</b>{b}</div>' for a, b in STEPS)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{esc(market)} Contract Map — {esc(m['contractor'])}</title>
<style>{CSS}</style></head><body>
<span class="badge">{badge}</span>
<h1>{esc(market)} Contract Map</h1>
<div class="sub">{prepared}<br>Prepared by {esc(company)}</div>

<h2>How your map is built</h2>
<div class="steps">{steps}</div>

<h2>Facilities that match your accounts{shown}</h2>
<table class="fac{dense}">
<tr><th>#</th><th>Facility</th><th>Area</th><th>Who decides</th><th>Why it fits you</th></tr>
{chr(10).join(rows)}
</table>
{fac_note}

<div class="page2"></div>
{bid_html}

<h2>Plans</h2>
{chr(10).join(plans)}
<p class="note">Prospects are contacted on business days. Monthly volumes are maximums that protect your inboxes and your local market. {covers}</p>

<div class="cta">{cta}</div>
<div class="foot">{foot}<br>{disclaimer}</div>
</body></html>
""", numbers, gp


def find_chrome():
    cands = [os.environ.get("CHROME_PATH", ""), "/opt/pw-browsers/chromium",
             shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
             shutil.which("google-chrome") or "", shutil.which("chrome") or "",
             r"C:\Program Files\Google\Chrome\Application\chrome.exe",
             r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
             r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def render_pdf(html_path, pdf_path):
    """Try Playwright (Node, then Python), then a local Chrome/Edge. Returns the method used or None."""
    url = "file://" + os.path.abspath(html_path).replace("\\", "/")
    if not url.startswith("file:///"):
        url = url.replace("file://", "file:///", 1)
    js = ("const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();"
          "const p=await b.newPage();await p.goto(process.argv[1]);"
          "await p.pdf({path:process.argv[2],format:'Letter',printBackground:true,preferCSSPageSize:true});"
          "await b.close();})().catch(e=>{console.error(e);process.exit(1)})")
    if shutil.which("node"):
        r = subprocess.run(["node", "-e", js, url, pdf_path], capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(pdf_path):
            return "playwright-node"
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            p.goto(url)
            p.pdf(path=pdf_path, format="Letter", print_background=True, prefer_css_page_size=True)
            b.close()
        return "playwright-python"
    except Exception:
        pass
    chrome = find_chrome()
    if chrome:
        r = subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={os.path.abspath(pdf_path)}", url], capture_output=True, text=True)
        if os.path.exists(pdf_path):
            return "chrome-headless"
    return None


def count_pages(pdf_path):
    data = open(pdf_path, "rb").read()
    return len(re.findall(rb"/Type\s*/Page(?!s)", data))


def main():
    args = sys.argv[1:]
    if not args:
        fail("usage: render_contract_map.py <map.json> [--settings FILE] [--out-dir DIR]")
    opts = {"--settings": ".claude/cleaning-pipeline.local.md", "--out-dir": None}
    pos = []
    i = 0
    while i < len(args):
        if args[i] in opts:
            if i + 1 >= len(args):
                fail(f"{args[i]} needs a value")
            opts[args[i]] = args[i + 1]
            i += 2
        else:
            pos.append(args[i])
            i += 1
    if len(pos) != 1:
        fail("give exactly one map file")
    map_path = pos[0]
    try:
        m = json.load(open(map_path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read {map_path}: {exc}")
    for key in ("contractor", "facilities", "bid"):
        if key not in m:
            fail(f"missing '{key}'")
    base = os.path.dirname(os.path.abspath(map_path))
    out_dir = opts["--out-dir"] or base
    os.makedirs(out_dir, exist_ok=True)
    slug = os.path.splitext(os.path.basename(map_path))[0]
    html_doc, numbers, gp = build_html(m, read_settings(opts["--settings"]), base)
    # Sample: 2 pages. Real map: 25 named facilities over pages 1-2, bid and plans on page 3.
    expected_pages = 2 if m.get("mode", "real") == "sample" else 3
    html_path = os.path.join(out_dir, slug + ".html")
    pdf_path = os.path.join(out_dir, slug + ".pdf")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(html_doc)
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    method = render_pdf(html_path, pdf_path)
    result = {"html": html_path, "pdf": pdf_path if method else None, "renderer": method,
              "pages": count_pages(pdf_path) if method else None, "bid": numbers,
              "recommended_gross_profit_month": gp}
    if not method:
        result["warning"] = ("No PDF renderer found (Playwright or Chrome/Edge). Open the HTML in a browser and "
                             "Print → Save as PDF, Letter size, background graphics on.")
    elif result["pages"] and result["pages"] > expected_pages:
        result["warning"] = (f"PDF has {result['pages']} pages; the layout is meant for {expected_pages}. "
                             "Shorten the 'why' texts to one short line each.")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
