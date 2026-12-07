#!/usr/bin/env python3
"""Build a Smartlead lead-import CSV from a daily batch file.

Only leads whose verification passed, that are not suppressed (opt-outs,
bounces, clients) and whose copy fields are complete are exported. Every
other lead is listed with the reason it was held back.

Usage:
    python3 build_smartlead_csv.py pipeline/batches/2026-12-08.json \
        [--suppress pipeline/suppression.txt] [--out pipeline/outbox/] [--cap 10] \
        [--compliance casl|can-spam]

With --compliance casl (the default) a lead is exported only if it carries
CASL consent evidence: consent.basis == "conspicuous-publication", a
consent.source_url, consent.found_text containing the email address,
consent.no_solicitation_notice false and consent.role_relevant true.

Batch file shape (written by the daily stage):
{
  "date": "2026-12-08",
  "leads": [
    {
      "email": "pat@example.com", "first_name": "Pat", "last_name": "Lee",
      "company_name": "Riverside Dental", "title": "Practice Manager",
      "phone": "", "website": "riversidedental.example", "city": "Austin", "state": "TX",
      "linkedin": "", "segment": "medical", "grade": "A", "score": 82,
      "ghl_contact_id": "abc123",
      "verify": {"status": "pass", "reasons": []},
      "fields": {"subject_line": "...", "opener": "...", "pain_point": "...", "cta": "..."}
    }
  ]
}

Columns written: email, first_name, last_name, company_name, phone_number,
website, location, linkedin_profile, then the custom fields title, segment,
subject_line, opener, pain_point, cta. Smartlead maps unknown columns to
custom fields, used in the sequence as {{subject_line}} etc.
"""
import csv
import json
import os
import re
import sys

STANDARD = ["email", "first_name", "last_name", "company_name", "phone_number",
            "website", "location", "linkedin_profile"]
CUSTOM = ["title", "segment", "subject_line", "opener", "pain_point", "cta"]
REQUIRED_FIELDS = {"subject_line": 60, "opener": 300, "pain_point": 300, "cta": 200}
PLACEHOLDER = re.compile(r"(\[CONFIRM\]|\bTODO\b|\bTBD\b|<[^>]{1,40}>|\{\{|\}\}|lorem ipsum)", re.I)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def fail(msg):
    print(f"build_smartlead_csv.py: {msg}", file=sys.stderr)
    sys.exit(2)


def parse_args(argv):
    opts = {"suppress": None, "out": None, "cap": None, "compliance": "casl"}
    pos = []
    it = iter(argv)
    for a in it:
        if a in ("--suppress", "--out", "--cap", "--compliance"):
            try:
                opts[a[2:]] = next(it)
            except StopIteration:
                fail(f"{a} needs a value")
        else:
            pos.append(a)
    if len(pos) != 1:
        fail("usage: build_smartlead_csv.py <batch.json> [--suppress file] [--out dir] [--cap n]")
    return pos[0], opts


def load_suppression(path):
    if not path or not os.path.exists(path):
        return set(), set()
    emails, domains = set(), set()
    with open(path) as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip().lower()
            if not line:
                continue
            (domains if line.startswith("@") else emails).add(line.lstrip("@") if line.startswith("@") else line)
    return emails, domains


def casl_problem(lead, email):
    c = lead.get("consent") or {}
    if c.get("basis") != "conspicuous-publication":
        return "no CASL consent evidence (email not shown as publicly published)"
    if not str(c.get("source_url", "")).startswith(("http://", "https://")):
        return "CASL consent missing source_url"
    if email not in str(c.get("found_text", "")).lower():
        return "CASL consent found_text does not contain the email address"
    if c.get("no_solicitation_notice") is not False:
        return "CASL: no-solicitation notice present or not checked"
    if c.get("role_relevant") is not True:
        return "CASL: role relevance not confirmed"
    return None


def check_lead(lead, seen, sup_emails, sup_domains, compliance="casl"):
    email = (lead.get("email") or "").strip().lower()
    if not EMAIL.match(email):
        return f"invalid or missing email '{email}'"
    if email in seen:
        return "duplicate email in batch"
    if email in sup_emails or email.split("@", 1)[1] in sup_domains:
        return "on suppression list"
    status = (lead.get("verify") or {}).get("status")
    if status != "pass":
        reasons = "; ".join((lead.get("verify") or {}).get("reasons") or []) or "not verified"
        return f"verification {status or 'missing'}: {reasons}"
    if compliance == "casl":
        problem = casl_problem(lead, email)
        if problem:
            return problem
    if not (lead.get("first_name") or "").strip():
        return "missing first_name"
    if not (lead.get("company_name") or "").strip():
        return "missing company_name"
    fields = lead.get("fields") or {}
    for name, limit in REQUIRED_FIELDS.items():
        val = (fields.get(name) or "").strip()
        if not val:
            return f"missing copy field '{name}'"
        if len(val) > limit:
            return f"copy field '{name}' is {len(val)} chars (max {limit})"
        if PLACEHOLDER.search(val):
            return f"placeholder left in '{name}'"
    return None


def main():
    batch_path, opts = parse_args(sys.argv[1:])
    try:
        with open(batch_path) as fh:
            batch = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read {batch_path}: {exc}")
    date = batch.get("date") or os.path.splitext(os.path.basename(batch_path))[0]
    cap = int(opts["cap"]) if opts["cap"] else None
    compliance = opts["compliance"].lower()
    if compliance not in ("casl", "can-spam"):
        fail("--compliance must be casl or can-spam")
    sup_emails, sup_domains = load_suppression(opts["suppress"])
    out_dir = opts["out"] or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(batch_path))), "outbox")
    os.makedirs(out_dir, exist_ok=True)

    rows, held, seen = [], [], set()
    # Highest score first so a cap keeps the best leads.
    leads = sorted(batch.get("leads", []), key=lambda l: -(l.get("score") or 0))
    for lead in leads:
        reason = check_lead(lead, seen, sup_emails, sup_domains, compliance)
        if not reason and cap is not None and len(rows) >= cap:
            reason = f"over daily cap of {cap}"
        if reason:
            held.append({"company": lead.get("company_name", ""), "email": lead.get("email", ""), "reason": reason})
            continue
        email = lead["email"].strip().lower()
        seen.add(email)
        f = lead["fields"]
        loc = ", ".join(x for x in (lead.get("city"), lead.get("state")) if x)
        rows.append({
            "email": email, "first_name": lead["first_name"].strip(),
            "last_name": (lead.get("last_name") or "").strip(),
            "company_name": lead["company_name"].strip(), "phone_number": lead.get("phone") or "",
            "website": lead.get("website") or "", "location": loc,
            "linkedin_profile": lead.get("linkedin") or "", "title": lead.get("title") or "",
            "segment": lead.get("segment") or "",
            **{k: f[k].strip() for k in REQUIRED_FIELDS},
        })

    csv_path = os.path.join(out_dir, f"smartlead-{date}.csv")
    if rows:
        with open(csv_path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=STANDARD + CUSTOM)
            w.writeheader()
            w.writerows(rows)
    result = {"date": date, "compliance": compliance, "csv": csv_path if rows else None, "exported": len(rows),
              "held_back": held}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
