#!/usr/bin/env python3
"""Dallas Contract Map fulfillment: intake -> build -> QA -> review -> send, with tracking.

Every form submission is stored, every request gets a due date (2 business days, America/Chicago,
skipping weekends and US federal holidays), and every status change is logged.

    received -> queued -> building -> needs_review | ready -> sent
    side states: needs_info (website or service area missing/unclear), failed (rejected or error)

Nothing is emailed by this script unless settings `map_send_enabled: true` AND a transport is connected.
Until then, receipts and map emails are written to the outbox as held drafts. Facilities are never contacted.

Commands (all take --db, default pipeline/map-fulfillment/map_fulfillment.db):
  init                                  create tables
  poll-ghl [--dry-run]                  read new GHL contacts tagged map-request (Buildy -> GHL Inbound Webhook)
  ingest --file rows.json               store form rows (Buildy export or webhook payloads, a list or one object)
  webhook < payload.json                store one webhook payload from stdin
  record-verify --id N --status S       record a MailVeri result (VALID, ROLE_ACCOUNT, CATCH_ALL, INVALID, UNKNOWN)
  unverified                            list request ids whose email still needs MailVeri
  import-facilities --file f.json       load facilities (id, name, address, city, lat, lon, category, employees, ...)
  suppress --kind email|domain|facility --value V [--reason R]
  claim --facility ID --customer C [--until YYYY-MM-DD]
  process [--site-fixtures f.json]      build every queued request (reads websites, selects 25, renders, QA)
  queue                                 the review queue
  approve --id N | reject --id N --reason R | requeue --id N
  send                                  send approved maps (refuses while sending is not enabled)
  tick                                  process + late check (run every 15 minutes)
  daily | weekly                        reports, with reconciliation and alerts
  show --id N                           one request with its history
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
TZ = ZoneInfo("America/Chicago")
WORK = os.environ.get("MAPF_WORK", os.path.join("pipeline", "map-fulfillment"))
DEFAULT_DB = os.path.join(WORK, "map_fulfillment.db")
SETTINGS = os.path.join(".claude", "cleaning-pipeline.local.md")
STATUSES = ("received", "queued", "building", "needs_review", "ready", "sent", "needs_info", "failed")
SENDABLE = ("VALID", "ROLE_ACCOUNT")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")

# ---------------------------------------------------------------- business days

def _nth_weekday(y, m, wd, n):
    d = date(y, m, 1)
    d += timedelta(days=(wd - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(y, m, wd):
    d = date(y, m + 1, 1) - timedelta(days=1) if m < 12 else date(y, 12, 31)
    return d - timedelta(days=(d.weekday() - wd) % 7)


def _observed(d):
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def us_holidays(y):
    """US federal holidays, observed dates."""
    return {
        _observed(date(y, 1, 1)), _nth_weekday(y, 1, 0, 3), _nth_weekday(y, 2, 0, 3), _last_weekday(y, 5, 0),
        _observed(date(y, 6, 19)), _observed(date(y, 7, 4)), _nth_weekday(y, 9, 0, 1), _nth_weekday(y, 10, 0, 2),
        _observed(date(y, 11, 11)), _nth_weekday(y, 11, 3, 4), _observed(date(y, 12, 25)),
        _observed(date(y + 1, 1, 1)),  # Jan 1 on a Saturday is observed on Dec 31
    }


def is_business_day(d):
    return d.weekday() < 5 and d not in us_holidays(d.year)


def add_business_days(start, n):
    """start: aware datetime. A request arriving on a weekend or holiday starts the clock at 8:00 am
    on the next business day. The due time keeps the clock time of the start."""
    s = start.astimezone(TZ)
    if not is_business_day(s.date()):
        d = s.date()
        while not is_business_day(d):
            d += timedelta(days=1)
        s = datetime.combine(d, time(8, 0), TZ)
    d, left = s.date(), n
    while left:
        d += timedelta(days=1)
        if is_business_day(d):
            left -= 1
    return datetime.combine(d, s.timetz())


def now():
    return datetime.now(TZ)


def iso(dt):
    return dt.astimezone(TZ).isoformat(timespec="seconds") if dt else None


def parse(ts):
    return datetime.fromisoformat(ts).astimezone(TZ) if ts else None

# ---------------------------------------------------------------- storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS form_submissions(
  id INTEGER PRIMARY KEY, source TEXT, source_id TEXT, received_at TEXT, payload TEXT,
  request_id INTEGER, merged INTEGER DEFAULT 0, UNIQUE(source, source_id));
CREATE TABLE IF NOT EXISTS map_requests(
  id INTEGER PRIMARY KEY, first_name TEXT, email TEXT, company_name TEXT, website TEXT, city TEXT,
  service_area TEXT, consent INTEGER, created_at TEXT, status TEXT, due_at TEXT, assigned_map_id INTEGER,
  sent_at TEXT, last_error TEXT,
  email_status TEXT, receipt_state TEXT, approved_at TEXT, late INTEGER DEFAULT 0,
  alert_1bd_at TEXT, alert_due_at TEXT, message_id TEXT, review_reason TEXT);
CREATE TABLE IF NOT EXISTS status_log(
  id INTEGER PRIMARY KEY, request_id INTEGER, from_status TEXT, to_status TEXT, at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS maps(
  id INTEGER PRIMARY KEY, request_id INTEGER, built_at TEXT, pdf_path TEXT, facility_ids TEXT,
  building_types TEXT, area TEXT, widened TEXT, qa TEXT);
CREATE TABLE IF NOT EXISTS facilities(
  id TEXT PRIMARY KEY, name TEXT, address TEXT, city TEXT, lat REAL, lon REAL, category TEXT,
  employees INTEGER, decision_maker TEXT, domain TEXT, flags TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS suppression(kind TEXT, value TEXT, reason TEXT, added_at TEXT, PRIMARY KEY(kind, value));
CREATE TABLE IF NOT EXISTS claims(facility_id TEXT, customer TEXT, claimed_at TEXT, until TEXT);
CREATE TABLE IF NOT EXISTS outbox(
  id INTEGER PRIMARY KEY, request_id INTEGER, kind TEXT, created_at TEXT, state TEXT, to_addr TEXT,
  subject TEXT, body TEXT, attachment TEXT, message_id TEXT, sent_at TEXT);
"""


def db(path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def log_err(request_id, where, exc):
    """Errors go to a log with the request id only, never names, emails or websites."""
    os.makedirs(WORK, exist_ok=True)
    msg = re.sub(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+", "<email>", str(exc))
    msg = re.sub(r"https?://\S+", "<url>", msg)
    with open(os.path.join(WORK, "errors.log"), "a") as fh:
        fh.write(f"{iso(now())} request={request_id} step={where} error={type(exc).__name__}: {msg[:300]}\n")


def set_status(con, rid, to, note="", **cols):
    assert to in STATUSES, to
    cur = con.execute("SELECT status FROM map_requests WHERE id=?", (rid,)).fetchone()
    frm = cur["status"] if cur else None
    sets = ", ".join(["status=?"] + [f"{k}=?" for k in cols])
    con.execute(f"UPDATE map_requests SET {sets} WHERE id=?", [to, *cols.values(), rid])
    con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                (rid, frm, to, iso(now()), note))
    con.commit()


def settings():
    try:
        from render_contract_map import read_settings
        return read_settings(SETTINGS)
    except Exception:
        return {}


def flag(s, key):
    return str(s.get(key, "false")).strip().lower() in ("true", "yes", "1")

# ---------------------------------------------------------------- intake

FIELD_ALIASES = {
    "first_name": ("first_name", "firstName", "first name", "name"),
    "email": ("email", "Email", "email_address"),
    "company_name": ("company_name", "companyName", "company", "Company"),
    "website": ("website", "Website", "site", "url"),
    "city": ("city", "City"),
    "service_area": ("service_area", "serviceArea", "service area", "areas_served"),
    "consent": ("consent", "Consent", "agree", "opt_in"),
    "created_at": ("created_at", "created_date", "createdAt", "submitted_at", "timestamp"),
    "source_id": ("id", "_id", "submission_id", "row_id"),
}


def pick(row, key):
    for k in FIELD_ALIASES[key]:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def truthy(v):
    return v is True or str(v).strip().lower() in ("true", "yes", "1", "on", "checked", "agreed")


def ingest_rows(con, rows, source):
    out = []
    for row in rows:
        payload = json.dumps(row, sort_keys=True)
        sid = str(pick(row, "source_id") or hashlib.sha256(payload.encode()).hexdigest()[:16])
        if con.execute("SELECT 1 FROM form_submissions WHERE source=? AND source_id=?", (source, sid)).fetchone():
            out.append({"source_id": sid, "result": "already stored"})
            continue
        ts = pick(row, "created_at")
        created = parse(ts) if ts else now()
        if created.tzinfo is None:
            created = created.replace(tzinfo=TZ)
        cur = con.execute("INSERT INTO form_submissions(source, source_id, received_at, payload) VALUES(?,?,?,?)",
                          (source, sid, iso(now()), payload))
        sub_id = cur.lastrowid
        email = str(pick(row, "email") or "").strip().lower()

        # Duplicate: same email within 7 days of an earlier request -> merge into it.
        dup = None
        if email:
            for r in con.execute("SELECT id, created_at FROM map_requests WHERE email=? ORDER BY id DESC", (email,)):
                if abs((created - parse(r["created_at"])).total_seconds()) <= 7 * 86400:
                    dup = r["id"]
                    break
        if dup:
            fill = {k: pick(row, k) for k in ("first_name", "company_name", "website", "city", "service_area")}
            ex = con.execute("SELECT * FROM map_requests WHERE id=?", (dup,)).fetchone()
            upd = {k: v for k, v in fill.items() if v and not ex[k]}   # fill gaps only, never overwrite
            if upd:
                con.execute(f"UPDATE map_requests SET {', '.join(f'{k}=?' for k in upd)} WHERE id=?", [*upd.values(), dup])
            con.execute("UPDATE form_submissions SET request_id=?, merged=1 WHERE id=?", (dup, sub_id))
            con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                        (dup, ex["status"], ex["status"], iso(now()), f"duplicate submission {sub_id} merged"
                         + (f"; filled {', '.join(upd)}" if upd else "")))
            con.commit()
            out.append({"source_id": sid, "result": f"merged into request {dup}"})
            if ex["status"] == "needs_info" and upd:
                set_status(con, dup, "queued", "missing details arrived in a duplicate submission")
            continue

        cur = con.execute(
            "INSERT INTO map_requests(first_name, email, company_name, website, city, service_area, consent, created_at, "
            "due_at, email_status, receipt_state) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (pick(row, "first_name"), email, pick(row, "company_name"), pick(row, "website"), pick(row, "city"),
             pick(row, "service_area"), 1 if truthy(pick(row, "consent")) else 0, iso(created),
             iso(add_business_days(created, 2)), "unverified", "not drafted"))
        rid = cur.lastrowid
        con.execute("UPDATE form_submissions SET request_id=? WHERE id=?", (rid, sub_id))
        set_status(con, rid, "received", f"submission {sub_id} from {source}")
        out.append({"source_id": sid, "result": f"request {rid}"} | triage(con, rid))
    return out


def suppressed(con, email):
    dom = email.split("@")[-1]
    return con.execute("SELECT reason FROM suppression WHERE (kind='email' AND value=?) OR (kind='domain' AND value=?)",
                       (email, dom)).fetchone()


def triage(con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    if not r["consent"]:
        set_status(con, rid, "failed", "rejected: no consent", last_error="rejected: no consent")
        return {"status": "failed", "reason": "no consent"}
    if not EMAIL_RE.match(r["email"] or ""):
        set_status(con, rid, "failed", "rejected: invalid email format", last_error="rejected: invalid email format")
        return {"status": "failed", "reason": "invalid email format"}
    s = suppressed(con, r["email"])
    if s:
        set_status(con, rid, "failed", "rejected: requester is suppressed", last_error="rejected: suppressed")
        return {"status": "failed", "reason": "suppressed"}
    missing = [k for k in ("website", "service_area") if not (r[k] or "").strip()]
    draft_receipt(con, rid)
    if missing:
        set_status(con, rid, "needs_info", f"missing {', '.join(missing)}", last_error=f"needs_info: missing {', '.join(missing)}")
        return {"status": "needs_info", "reason": f"missing {', '.join(missing)}"}
    set_status(con, rid, "queued", "intake checks passed")
    return {"status": "queued"}


def draft_receipt(con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    due = parse(r["due_at"])
    s = settings()
    body = (f"Hi {r['first_name'] or 'there'},\n\n"
            f"Got your request. Your Dallas Contract Map for {r['company_name'] or 'your company'} will be in your inbox "
            f"by {due:%A, %B} {due.day}.\n\n{s.get('sender_name', 'Joe George')}\n{s.get('company_name', 'TeamAir AI')}\n"
            f"{s.get('mailing_address', '')}\nReply 'stop' and you won't hear from us again.")
    con.execute("INSERT INTO outbox(request_id, kind, created_at, state, to_addr, subject, body) VALUES(?,?,?,?,?,?,?)",
                (rid, "receipt", iso(now()), "held", r["email"],
                 f"Your Dallas Contract Map: due {due:%b} {due.day}", body))
    con.execute("UPDATE map_requests SET receipt_state='drafted, held until sending is enabled' WHERE id=?", (rid,))
    con.commit()

# ---------------------------------------------------------------- building

CATEGORY_WORDS = {
    "medical": r"medical|clinic|healthcare|physician|urgent care|surgery center|hospital",
    "dental": r"dental|dentist|orthodont",
    "office": r"office|corporate|commercial office|business park",
    "school": r"school|education|campus|classroom|university|college",
    "daycare": r"daycare|day care|child ?care|preschool|learning center",
    "church": r"church|worship|ministr|faith",
    "warehouse": r"warehouse|industrial|distribution|manufactur",
    "retail": r"retail|store|showroom|shopping",
    "gym": r"gym|fitness|athletic club",
    "property": r"property manag|hoa|apartment|multifamily|common area",
}
ADJACENT = {"medical": ["dental", "office"], "dental": ["medical", "office"], "office": ["medical", "property"],
            "school": ["daycare", "church"], "daycare": ["school", "church"], "church": ["school", "daycare"],
            "warehouse": ["retail", "office"], "retail": ["gym", "office"], "gym": ["retail", "office"],
            "property": ["office", "retail"]}
TITLES = {"medical": "Practice administrator", "dental": "Office manager", "office": "Property or facilities manager",
          "school": "Business manager or facilities director", "daycare": "Center director",
          "church": "Church administrator", "warehouse": "Operations or facilities manager",
          "retail": "Store or district manager", "gym": "General manager", "property": "Property manager"}
LABELS = {"medical": "Medical office", "dental": "Dental office", "office": "Office", "school": "School",
          "daycare": "Child care center", "church": "Church", "warehouse": "Warehouse", "retail": "Retail store",
          "gym": "Fitness center", "property": "Managed property"}
EXCLUDE_WORDS = re.compile(r"staffing|recruit|temp agency|employment agency|virtual office|remote[- ]only|"
                           r"fully remote|mailbox|registered agent", re.I)
# City centres for DFW service areas (lat, lon). Unknown places -> needs_info.
PLACES = {
    "dallas": (32.7767, -96.7970), "fort worth": (32.7555, -97.3308), "plano": (33.0198, -96.6989),
    "irving": (32.8140, -96.9489), "garland": (32.9126, -96.6389), "arlington": (32.7357, -97.1081),
    "richardson": (32.9483, -96.7299), "frisco": (33.1507, -96.8236), "mckinney": (33.1972, -96.6398),
    "carrollton": (32.9756, -96.8899), "denton": (33.2148, -97.1331), "addison": (32.9618, -96.8292),
    "grand prairie": (32.7460, -96.9978), "mesquite": (32.7668, -96.5992), "lewisville": (33.0462, -96.9942),
    "allen": (33.1032, -96.6706), "highland park": (32.8335, -96.7920), "university park": (32.8501, -96.8003),
    "farmers branch": (32.9265, -96.8961), "coppell": (32.9546, -97.0150), "grapevine": (32.9343, -97.0781),
    "euless": (32.8371, -97.0820), "bedford": (32.8440, -97.1431), "hurst": (32.8235, -97.1706),
    "rowlett": (32.9029, -96.5639), "rockwall": (32.9312, -96.4597), "wylie": (33.0151, -96.5389),
    "southlake": (32.9412, -97.1342), "keller": (32.9346, -97.2517), "duncanville": (32.6518, -96.9083),
    "desoto": (32.5899, -96.8570), "cedar hill": (32.5885, -96.9561), "lancaster": (32.5921, -96.7561),
    "the colony": (33.0807, -96.8928), "flower mound": (33.0146, -97.0970), "dfw": (32.8998, -97.0403),
}
CITY_RADIUS = 6.0   # a named city counts as everything within 6 miles of its centre
MAX_EXTRA_RADIUS = 10.0


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def parse_area(text):
    """'Plano, Allen and McKinney' or 'within 10 miles of Dallas' or '5 mi Richardson'.
    Returns {"zones": [{"place", "center", "radius"}]} or raises ValueError."""
    t = (text or "").lower().replace("&", ",").replace(" and ", ",").replace(";", ",")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:mi|mile|miles)\b(?:\s*(?:radius\s*)?(?:of|from|around))?\s*([a-z .'-]+)", t)
    if m and m.group(2).strip() in PLACES:
        p = m.group(2).strip()
        return {"zones": [{"place": p.title(), "center": PLACES[p], "radius": float(m.group(1))}]}
    zones, unknown = [], []
    for part in [x.strip(" .") for x in t.split(",") if x.strip(" .")]:
        part = re.sub(r"^(the )?(city of |greater )", "", part).replace(" tx", "").replace(" texas", "").strip()
        if part in PLACES:
            zones.append({"place": part.title(), "center": PLACES[part], "radius": CITY_RADIUS})
        elif part in ("dfw", "dallas-fort worth", "dallas fort worth", "metroplex", "north texas"):
            zones.append({"place": "DFW", "center": PLACES["dfw"], "radius": 30.0})
        else:
            unknown.append(part)
    if not zones:
        raise ValueError("service area not recognised")
    if unknown:
        raise ValueError(f"service area has places I can't locate: {', '.join(unknown)}")
    return {"zones": zones}


def inside(area, lat, lon, extra=0.0):
    return any(miles(z["center"], (lat, lon)) <= z["radius"] + extra for z in area["zones"])


def site_text(url, fixtures):
    host = urllib.parse.urlparse(url if "//" in url else "https://" + url).netloc.lower().removeprefix("www.")
    if fixtures is not None:
        if host not in fixtures:
            raise ValueError("website not readable (no fixture)")
        return fixtures[host]
    from site_contacts import fetch, visible_text
    texts = []
    for path in ("", "/services", "/about"):
        try:
            texts.append(visible_text(fetch(f"https://{host}{path}")))
        except Exception:
            continue
    if not texts:
        raise ValueError("website could not be read")
    return " ".join(texts)


def building_types(text):
    counts = {c: len(re.findall(p, text, re.I)) for c, p in CATEGORY_WORDS.items()}
    found = [c for c, n in sorted(counts.items(), key=lambda kv: -kv[1]) if n >= 2]
    if "office" in found and len(found) > 1 and counts["office"] < 4:
        found.remove("office")   # "office" alone is too common a word to count unless repeated
    return found[:3]


def eligible(con, f, requester):
    flags = (f["flags"] or "").lower()
    if not f["lat"] or not f["lon"]:
        return False, "no location"
    if not (f["employees"] and 11 <= f["employees"] <= 200):
        return False, "size"
    if "staffing" in flags or "remote" in flags or EXCLUDE_WORDS.search(f"{f['name']} {flags}"):
        return False, "staffing/remote"
    if con.execute("SELECT 1 FROM suppression WHERE (kind='facility' AND value=?) OR (kind='domain' AND value=?)",
                   (f["id"], f["domain"] or "~")).fetchone():
        return False, "suppressed"
    today = date.today().isoformat()
    c = con.execute("SELECT customer FROM claims WHERE facility_id=? AND (until IS NULL OR until>=?)",
                    (f["id"], today)).fetchone()
    if c and c["customer"].lower() not in (requester["email"], (requester["company_name"] or "").lower()):
        return False, "claimed"
    return True, ""


def select_facilities(con, req, area, types):
    pool = [f for f in con.execute("SELECT * FROM facilities") if eligible(con, f, req)[0]]

    def take(cats, extra):
        rows = [f for f in pool if f["category"] in cats and inside(area, f["lat"], f["lon"], extra)]
        centre = area["zones"][0]["center"]
        rows.sort(key=lambda f: (cats.index(f["category"]), min(miles(z["center"], (f["lat"], f["lon"])) for z in area["zones"])))
        return rows

    widened = []
    cats, extra = list(types), 0.0
    rows = take(cats, extra)
    while len(rows) < 25 and extra < MAX_EXTRA_RADIUS:
        extra = min(MAX_EXTRA_RADIUS, extra + 2.5)
        rows = take(cats, extra)
    if extra:
        widened.append(f"radius widened by {extra:g} miles beyond the stated area")
    if len(rows) < 25:
        for t in types:
            for adj in ADJACENT.get(t, []):
                if adj not in cats and len(take(cats, extra)) < 25:
                    cats.append(adj)
                    widened.append(f"added adjacent category: {LABELS[adj].lower()}")
        rows = take(cats, extra)
    seen, out = set(), []
    for f in rows:                      # one row per facility, also when the import held duplicates
        key = (f["name"].strip().lower(), (f["address"] or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out[:25], widened, cats, extra


def why(f, types, beyond):
    base = f"{LABELS.get(f['category'], f['category'])}, ~{f['employees']} staff"
    tail = "matches your work" if f["category"] in types else "next to your niche"
    if beyond:
        tail = "just outside your area"
    return f"{base}, {tail}"[:60]


CLAIM_WORDS = re.compile(r"\bour clients\b|\bwe helped\b|\bcase stud|\btestimonial|\bresults:|\bproven\b|"
                         r"\bguaranteed (?:leads|results|accounts)\b|\b\d+% (?:more|increase|growth)\b", re.I)


def qa(con, req, area, types, cats, extra, picked, html):
    problems = []
    if len(picked) != 25:
        problems.append(f"{len(picked)} rows, need exactly 25")
    keys = [(f["name"].lower(), (f["address"] or "").lower()) for f in picked]
    if len(set(keys)) != len(keys) or len({f['id'] for f in picked}) != len(picked):
        problems.append("duplicate facilities")
    for f in picked:
        ok, why_not = eligible(con, f, req)
        if not ok and why_not in ("suppressed", "claimed"):
            problems.append(f"facility {f['id']} is {why_not}")
        if not f["decision_maker"] and f["category"] not in TITLES:
            problems.append(f"facility {f['id']} has no decision-maker title")
        if not inside(area, f["lat"], f["lon"], extra):
            problems.append(f"facility {f['id']} outside the service area")
        elif not inside(area, f["lat"], f["lon"]) and not extra:
            problems.append(f"facility {f['id']} outside the stated area with no recorded widening")
    if CLAIM_WORDS.search(re.sub(r"<[^>]+>", " ", html)):
        problems.append("map text contains a client or results claim")
    plain = re.sub(r"<[^>]+>", " ", html).lower()
    if "example" not in plain or "not a quote" not in plain:
        problems.append("sample bid is not labeled as an example")
    return problems


def bid_block():
    est = os.path.join(ROOT, "examples", "contract-map-sample", "estimates")
    sample = json.load(open(os.path.join(ROOT, "examples", "contract-map-sample", "sample-contract-map.json")))
    bid = sample["bid"]
    bid["title"] = "Example bid: " + bid["title"]
    for o in bid["options"]:
        o["walkthrough"] = os.path.join(est, os.path.basename(o["walkthrough"]))
    return bid


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', "", s).strip()[:80] or "Company"


def build_one(con, req, fixtures):
    rid = req["id"]
    set_status(con, rid, "building", "build started")
    try:
        area = parse_area(req["service_area"])
    except ValueError as e:
        set_status(con, rid, "needs_info", str(e), last_error=f"needs_info: {e}")
        return {"id": rid, "status": "needs_info", "reason": str(e)}
    try:
        types = building_types(site_text(req["website"], fixtures))
    except Exception as e:
        log_err(rid, "website", e)
        set_status(con, rid, "needs_info", "website unreadable", last_error="needs_info: website unreadable")
        return {"id": rid, "status": "needs_info", "reason": "website unreadable"}
    if not types:
        set_status(con, rid, "needs_info", "no building types found on the website",
                   last_error="needs_info: building types unclear")
        return {"id": rid, "status": "needs_info", "reason": "building types unclear on website"}

    picked, widened, cats, extra = select_facilities(con, req, area, types)
    rows = [{"name": f["name"], "address": f["address"], "area": f["city"],
             "decision_maker": f["decision_maker"] or TITLES.get(f["category"], ""),
             "why": why(f, types, extra and not inside(area, f["lat"], f["lon"]))} for f in picked]
    zones = ", ".join(z["place"] if z["radius"] == CITY_RADIUS else f"{z['radius']:g} mi of {z['place']}" for z in area["zones"])
    company = req["company_name"] or "Your company"
    m = {"mode": "real", "market": "Dallas", "contractor": company,
         "contractor_description": (f"commercial cleaning in {zones}, focused on {', '.join(LABELS[t].lower() + 's' for t in types)}"
                                    + (f". To reach 25 good fits we {' and '.join(w.replace('radius widened', 'widened the radius').replace('added adjacent category:', 'added') for w in widened)}"
                                       if widened else "")),
         "facilities": rows or [{"name": "-", "decision_maker": "-"}], "total_facilities": 25, "bid": bid_block()}
    outdir = os.path.join(WORK, "maps", f"request-{rid}")
    os.makedirs(outdir, exist_ok=True)
    mpath = os.path.join(outdir, "map.json")
    json.dump(m, open(mpath, "w"), indent=2)
    r = subprocess.run([sys.executable, os.path.join(HERE, "render_contract_map.py"), mpath, "--settings", SETTINGS],
                       capture_output=True, text=True)
    if r.returncode:
        log_err(rid, "render", RuntimeError(r.stderr.strip()[-300:]))
        set_status(con, rid, "failed", "render failed", last_error="failed: render error (see errors.log)")
        return {"id": rid, "status": "failed", "reason": "render error"}
    res = json.loads(r.stdout.strip().splitlines()[-1])
    pdf = os.path.join(outdir, f"Dallas Contract Map - {safe_name(company)}.pdf")
    if res.get("pdf"):
        shutil.move(res["pdf"], pdf)
    html = open(res["html"], encoding="utf-8").read()
    problems = qa(con, req, area, types, cats, extra, picked, html)
    if not res.get("pdf"):
        problems.append("no PDF renderer available")
    if res.get("warning") and res.get("pdf"):
        problems.append(res["warning"])
    cur = con.execute("INSERT INTO maps(request_id, built_at, pdf_path, facility_ids, building_types, area, widened, qa) "
                      "VALUES(?,?,?,?,?,?,?,?)",
                      (rid, iso(now()), pdf, json.dumps([f["id"] for f in picked]), json.dumps(types),
                       json.dumps(area), json.dumps(widened), json.dumps(problems)))
    mid = cur.lastrowid
    note = ("; ".join(widened) + "; ") if widened else ""
    if problems:
        set_status(con, rid, "needs_review", note + "QA: " + "; ".join(problems), assigned_map_id=mid,
                   review_reason="; ".join(problems), last_error=None)
    else:
        set_status(con, rid, "ready", note + "QA passed; waiting for approval", assigned_map_id=mid,
                   review_reason=None, last_error=None)
    return {"id": rid, "status": "needs_review" if problems else "ready", "facilities": len(picked),
            "types": types, "widened": widened, "qa_problems": problems, "pdf": pdf}


def process(con, fixtures=None):
    out = []
    for req in con.execute("SELECT * FROM map_requests WHERE status='queued' ORDER BY due_at").fetchall():
        try:
            out.append(build_one(con, req, fixtures))
        except Exception as e:
            log_err(req["id"], "build", e)
            set_status(con, req["id"], "failed", "build error", last_error="failed: build error (see errors.log)")
            out.append({"id": req["id"], "status": "failed"})
    s = settings()
    if flag(s, "map_auto_send"):
        for r in con.execute("SELECT r.id FROM map_requests r JOIN maps m ON m.id=r.assigned_map_id "
                             "WHERE r.status='ready' AND r.approved_at IS NULL AND m.widened='[]'").fetchall():
            approve(con, r["id"], "auto-send: QA passed")   # widened maps always wait for a person
    return out

# ---------------------------------------------------------------- review and send

def map_email(con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    m = con.execute("SELECT * FROM maps WHERE id=?", (r["assigned_map_id"],)).fetchone()
    s = settings()
    widened = json.loads(m["widened"] or "[]")
    extra = (" To reach 25 good fits I " + " and ".join(w.replace("radius widened", "widened the radius")
                                                         .replace("added adjacent category:", "added")
                                                         for w in widened) + "; those rows are marked.") if widened else ""
    body = (f"Hi {r['first_name'] or 'there'},\n\n"
            f"Here's the Dallas Contract Map for {r['company_name']}: 25 facilities in your area that match the "
            f"buildings you clean, with the role that usually signs the cleaning contract at each, plus an example "
            f"priced bid.{extra}\n\nIf you'd like a hand going after any of them, reply and we'll set up a quick call.\n\n"
            f"{s.get('sender_name', 'Joe George')}\n{s.get('company_name', 'TeamAir AI')}\n{s.get('mailing_address', '')}\n"
            "Reply 'stop' and you won't hear from us again.")
    return f"Your Dallas Contract Map, {r['company_name']}", body, m["pdf_path"]


def approve(con, rid, note="approved"):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    if not r or r["status"] != "ready":
        raise SystemExit(f"request {rid} is not ready (status {r['status'] if r else 'missing'})")
    subj, body, pdf = map_email(con, rid)
    con.execute("UPDATE map_requests SET approved_at=? WHERE id=?", (iso(now()), rid))
    con.execute("INSERT INTO outbox(request_id, kind, created_at, state, to_addr, subject, body, attachment) "
                "VALUES(?,?,?,?,?,?,?,?)", (rid, "map", iso(now()), "approved, held", r["email"], subj, body, pdf))
    con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                (rid, "ready", "ready", iso(now()), note + "; map email drafted"))
    con.commit()


def send(con):
    s = settings()
    if not flag(s, "map_send_enabled"):
        return {"sent": 0, "note": "Sending is not enabled (settings map_send_enabled). Drafts stay in the outbox."}
    raise SystemExit("map_send_enabled is true but no email transport is connected yet; connect one first.")

# ---------------------------------------------------------------- accountability

def check_late(con):
    alerts, t = [], now()
    for r in con.execute("SELECT * FROM map_requests WHERE status NOT IN ('sent','failed')").fetchall():
        created, due = parse(r["created_at"]), parse(r["due_at"])
        not_ready = r["status"] not in ("ready",) or not r["approved_at"]
        if r["status"] != "ready" and not r["alert_1bd_at"] and t >= add_business_days(created, 1):
            con.execute("UPDATE map_requests SET alert_1bd_at=? WHERE id=?", (iso(t), r["id"]))
            alerts.append(f"Request {r['id']} not ready 1 business day after arrival (status {r['status']}).")
        if not_ready and t >= due and not r["late"]:
            con.execute("UPDATE map_requests SET late=1, alert_due_at=? WHERE id=?", (iso(t), r["id"]))
            con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                        (r["id"], r["status"], r["status"], iso(t), "LATE: passed due_at"))
            alerts.append(f"Request {r['id']} is LATE: due {due:%a %b %d %H:%M}, status {r['status']}.")
    con.commit()
    if alerts:
        os.makedirs(WORK, exist_ok=True)
        with open(os.path.join(WORK, "alerts.md"), "a") as fh:
            fh.writelines(f"- {iso(t)} {a}\n" for a in alerts)
    return alerts


def reconcile(con):
    subs = con.execute("SELECT COUNT(*) FROM form_submissions").fetchone()[0]
    linked = con.execute("SELECT COUNT(*) FROM form_submissions WHERE request_id IS NOT NULL").fetchone()[0]
    merged = con.execute("SELECT COUNT(*) FROM form_submissions WHERE merged=1").fetchone()[0]
    reqs = con.execute("SELECT COUNT(*) FROM map_requests").fetchone()[0]
    sent_req = con.execute("SELECT COUNT(*) FROM map_requests WHERE status='sent'").fetchone()[0]
    sent_out = con.execute("SELECT COUNT(*) FROM outbox WHERE kind='map' AND sent_at IS NOT NULL").fetchone()[0]
    issues = []
    if linked != subs:
        issues.append(f"{subs - linked} submissions not linked to a request")
    if subs - merged != reqs:
        issues.append(f"submissions minus merged ({subs - merged}) != requests ({reqs})")
    if sent_req != sent_out:
        issues.append(f"requests marked sent ({sent_req}) != map emails sent ({sent_out})")
    return {"form_submissions": subs, "merged_duplicates": merged, "map_requests": reqs, "maps_sent": sent_out,
            "mismatches": issues or ["none"]}


def daily(con):
    alerts = check_late(con)
    counts = {s: 0 for s in STATUSES}
    for r in con.execute("SELECT status, COUNT(*) n FROM map_requests GROUP BY status"):
        counts[r["status"]] = r["n"]
    today = now().date().isoformat()
    return {"date": today,
            "received_today": con.execute("SELECT COUNT(*) FROM map_requests WHERE substr(created_at,1,10)=?", (today,)).fetchone()[0],
            "built": con.execute("SELECT COUNT(*) FROM maps").fetchone()[0],
            "awaiting_review": counts["ready"] + counts["needs_review"],
            "sent": counts["sent"], "late": con.execute("SELECT COUNT(*) FROM map_requests WHERE late=1").fetchone()[0],
            "needs_info": counts["needs_info"], "failed": counts["failed"], "by_status": counts,
            "reconciliation": reconcile(con), "alerts": alerts}


def weekly(con):
    since = (now() - timedelta(days=7)).isoformat()
    rows = con.execute("SELECT * FROM map_requests WHERE created_at>=?", (since,)).fetchall()
    sent = [r for r in rows if r["sent_at"]]
    hours = [(parse(r["sent_at"]) - parse(r["created_at"])).total_seconds() / 3600 for r in sent]
    on_time = [r for r in sent if parse(r["sent_at"]) <= parse(r["due_at"])]
    return {"week_ending": now().date().isoformat(), "requests": len(rows), "sent": len(sent),
            "avg_hours_to_send": round(sum(hours) / len(hours), 1) if hours else None,
            "pct_sent_within_2_business_days": round(100 * len(on_time) / len(rows), 1) if rows else None}


def queue(con):
    out = []
    for r in con.execute("SELECT * FROM map_requests WHERE status IN ('ready','needs_review','needs_info') ORDER BY due_at"):
        m = con.execute("SELECT * FROM maps WHERE id=?", (r["assigned_map_id"],)).fetchone() if r["assigned_map_id"] else None
        out.append({"id": r["id"], "company": r["company_name"], "status": r["status"], "due": r["due_at"],
                    "late": bool(r["late"]), "email_check": r["email_status"],
                    "approved": bool(r["approved_at"]), "why": r["review_reason"] or r["last_error"],
                    "widened": json.loads(m["widened"]) if m else None, "pdf": m["pdf_path"] if m else None})
    return out


# ---------------------------------------------------------------- GHL intake (Buildy form -> GHL Inbound Webhook)

def ghl_contact_to_row(c, keys):
    """keys: field id -> fieldKey suffix. Returns a form row for ingest_rows."""
    cf = {keys.get(f.get("id")): f.get("value") for f in c.get("customFields", []) if keys.get(f.get("id"))}
    return {"id": cf.get("map_submission_id") or f"ghl-{c['id']}", "first_name": c.get("firstName"),
            "email": c.get("email"), "company_name": c.get("companyName"),
            "website": cf.get("map_website") or c.get("website"), "city": cf.get("map_city") or c.get("city"),
            "service_area": cf.get("map_service_area"), "consent": cf.get("map_consent"),
            "created_at": cf.get("map_submitted_at") or c.get("dateAdded")}


def poll_ghl(con, location, dry=False):
    from ghl_opportunity import call
    keys = {f["id"]: f["fieldKey"].split(".", 1)[1] for f in call("GET", f"/locations/{location}/customFields")["customFields"]}
    found, page = [], 1
    while True:
        r = call("POST", "/contacts/search", {"locationId": location, "page": page, "pageLimit": 100,
                                              "filters": [{"field": "tags", "operator": "contains", "value": ["map-request"]}]})
        cs = r.get("contacts", [])
        found += [c for c in cs if "map-request-ingested" not in (c.get("tags") or [])]
        if len(cs) < 100:
            break
        page += 1
    results = []
    for c in found:
        row = ghl_contact_to_row(c, keys)
        if dry:
            results.append({"contact": c["id"], "would_ingest": True})
            continue
        res = ingest_rows(con, [row], "buildy-ghl")
        call("POST", f"/contacts/{c['id']}/tags", {"tags": ["map-request-ingested"]})
        results.append({"contact": c["id"], **res[0]})
    return {"new_contacts": len(found), "results": results}

# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--file")
    ap.add_argument("--source", default="buildy")
    ap.add_argument("--id", type=int)
    ap.add_argument("--status")
    ap.add_argument("--kind")
    ap.add_argument("--value")
    ap.add_argument("--reason", default="")
    ap.add_argument("--facility")
    ap.add_argument("--customer")
    ap.add_argument("--until")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--site-fixtures", help="test only: JSON {domain: page text} instead of reading websites")
    a = ap.parse_args()
    con = db(a.db)
    fx = json.load(open(a.site_fixtures)) if a.site_fixtures else None
    c = a.cmd
    if c == "init":
        res = {"db": a.db, "ok": True}
    elif c == "ingest":
        data = json.load(open(a.file))
        res = ingest_rows(con, data if isinstance(data, list) else [data], a.source)
    elif c == "poll-ghl":
        loc = settings().get("ghl_location_id", "").strip('"')
        res = poll_ghl(con, loc, dry=a.dry_run)
    elif c == "webhook":
        data = json.load(sys.stdin)
        res = ingest_rows(con, data if isinstance(data, list) else [data], a.source + "-webhook")
    elif c == "record-verify":
        st = a.status.upper()
        con.execute("UPDATE map_requests SET email_status=? WHERE id=?", (st, a.id))
        con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) SELECT id, status, status, ?, ? "
                    "FROM map_requests WHERE id=?", (iso(now()), f"MailVeri: {st}", a.id))
        con.commit()
        res = {"id": a.id, "email_status": st, "sendable": st in SENDABLE}
    elif c == "unverified":
        res = [dict(id=r["id"]) for r in con.execute(
            "SELECT id FROM map_requests WHERE email_status='unverified' AND status NOT IN ('failed')")]
    elif c == "import-facilities":
        rows = json.load(open(a.file))
        for f in rows:
            con.execute("INSERT OR REPLACE INTO facilities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (str(f["id"]), f["name"], f.get("address"), f.get("city"), f.get("lat"), f.get("lon"),
                         f.get("category"), f.get("employees"), f.get("decision_maker"), f.get("domain"),
                         f.get("flags", ""), f.get("source", "")))
        con.commit()
        res = {"facilities": con.execute("SELECT COUNT(*) FROM facilities").fetchone()[0]}
    elif c == "suppress":
        con.execute("INSERT OR REPLACE INTO suppression VALUES(?,?,?,?)", (a.kind, a.value.lower(), a.reason, iso(now())))
        con.commit()
        res = {"suppressed": a.kind}
    elif c == "claim":
        con.execute("INSERT INTO claims VALUES(?,?,?,?)", (a.facility, a.customer, iso(now()), a.until))
        con.commit()
        res = {"claimed": a.facility}
    elif c == "process":
        res = process(con, fx)
    elif c == "queue":
        res = queue(con)
    elif c == "approve":
        approve(con, a.id)
        res = {"approved": a.id, "note": "map email drafted and held; nothing sent"}
    elif c == "reject":
        set_status(con, a.id, "needs_review", f"rejected by reviewer: {a.reason}", review_reason=a.reason)
        res = {"rejected": a.id}
    elif c == "requeue":
        set_status(con, a.id, "queued", "requeued by reviewer")
        res = {"requeued": a.id}
    elif c == "send":
        res = send(con)
    elif c == "tick":
        loc = settings().get("ghl_location_id", "").strip('"')
        intake = poll_ghl(con, loc) if loc and not fx else {"skipped": "no GHL location or test run"}
        res = {"intake": intake, "built": process(con, fx), "alerts": check_late(con)}
    elif c == "daily":
        res = daily(con)
    elif c == "weekly":
        res = weekly(con)
    elif c == "show":
        r = con.execute("SELECT * FROM map_requests WHERE id=?", (a.id,)).fetchone()
        res = {"request": dict(r) if r else None,
               "history": [dict(x) for x in con.execute("SELECT from_status, to_status, at, note FROM status_log "
                                                         "WHERE request_id=? ORDER BY id", (a.id,))]}
    else:
        ap.error(f"unknown command {c}")
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
