"""Dallas Contract Map fulfillment: tracking, map building, QA, approval and email drafts.

One row per request in map_requests; every status change in status_log. Storage is SQLite in DATA_DIR
(a Railway volume in production). Integrations (GHL, MailVeri, email) live in integrations.py and are
passed in, so tests run with fakes and nothing real is contacted.

Status machine: received -> queued -> building -> needs_review | ready -> sent
side states: needs_info (website or service area missing/unclear), failed (rejected or error)
"""
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
TZ = ZoneInfo("America/Chicago")
STATUSES = ("received", "queued", "building", "needs_review", "ready", "sent", "needs_info", "failed")
SENDABLE = ("VALID", "ROLE_ACCOUNT")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
REPEAT_WINDOW_DAYS = 30
CLAIM_DAYS = 90
COOLDOWN_DAYS = 30


def env(key, default=""):
    return os.environ.get(key, default).strip()


def flag(key, default="false"):
    return env(key, default).lower() in ("1", "true", "yes", "on")


class Config:
    """All behaviour switches come from environment variables (Railway variables in production)."""
    def __init__(self):
        self.data_dir = env("DATA_DIR", os.path.join(ROOT, "pipeline", "fulfillment-data"))
        self.mode = env("MODE", "test").lower()                      # test (default) | live
        self.test_recipient = env("TEST_RECIPIENT", "joeygeorge500@gmail.com")
        self.alert_email = env("ALERT_EMAIL", "joeygeorge500@gmail.com")
        self.send_enabled = flag("SEND_ENABLED")                     # master switch, off until Joe says yes
        self.sender_mailbox = env("SENDER_MAILBOX")                  # not chosen yet; sends blocked while empty
        self.auto_approve = flag("AUTO_APPROVE")                     # off: every map waits for Joe
        self.bid_confirmed = flag("BID_ASSUMPTIONS_CONFIRMED")       # off: QA holds every map
        self.public_url = env("PUBLIC_URL", "http://localhost:8080")
        self.settings_file = env("SETTINGS_FILE", os.path.join(ROOT, ".claude", "cleaning-pipeline.local.md"))
        os.makedirs(self.data_dir, exist_ok=True)

    @property
    def db_path(self):
        return os.path.join(self.data_dir, "fulfillment.db")

    def recipient(self, real):
        return self.test_recipient if self.mode != "live" else real

# ---------------------------------------------------------------- time

def _nth(y, m, wd, n):
    d = date(y, m, 1)
    return d + timedelta(days=(wd - d.weekday()) % 7, weeks=n - 1)


def _last(y, m, wd):
    d = (date(y, m + 1, 1) if m < 12 else date(y + 1, 1, 1)) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - wd) % 7)


def _obs(d):
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def us_holidays(y):
    return {_obs(date(y, 1, 1)), _nth(y, 1, 0, 3), _nth(y, 2, 0, 3), _last(y, 5, 0), _obs(date(y, 6, 19)),
            _obs(date(y, 7, 4)), _nth(y, 9, 0, 1), _nth(y, 10, 0, 2), _obs(date(y, 11, 11)), _nth(y, 11, 3, 4),
            _obs(date(y, 12, 25)), _obs(date(y + 1, 1, 1))}


def is_business_day(d):
    return d.weekday() < 5 and d not in us_holidays(d.year)


def add_business_days(start, n):
    """Mon-Fri, skipping US federal holidays. A request that arrives on a weekend or holiday starts
    the clock at 8:00 am on the next business day; the due time keeps the start's clock time."""
    s = start.astimezone(TZ)
    if not is_business_day(s.date()):
        d = s.date()
        while not is_business_day(d):
            d += timedelta(days=1)
        s = datetime.combine(d, time(8, 0), TZ)
    d, step = s.date(), 1 if n >= 0 else -1
    for _ in range(abs(n)):
        d += timedelta(days=step)
        while not is_business_day(d):
            d += timedelta(days=step)
    return datetime.combine(d, s.timetz())


def now():
    return datetime.now(TZ)


def iso(dt):
    return dt.astimezone(TZ).isoformat(timespec="seconds") if dt else None


def parse(ts):
    if not ts:
        return None
    dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=TZ)).astimezone(TZ)

# ---------------------------------------------------------------- storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions(
  id INTEGER PRIMARY KEY, map_request_id TEXT UNIQUE, channel TEXT, received_at TEXT, payload TEXT, request_id INTEGER);
CREATE TABLE IF NOT EXISTS map_requests(
  id INTEGER PRIMARY KEY, map_request_id TEXT, received_at TEXT, due_at TEXT, company TEXT, first_name TEXT,
  email TEXT, website TEXT, city TEXT, service_area TEXT, consent INTEGER, consent_text TEXT, status TEXT,
  map_id INTEGER, qa_result TEXT, approved_by TEXT, sent_at TEXT, last_error TEXT,
  email_check TEXT DEFAULT 'unchecked', ghl_contact_id TEXT, alert_before_due_at TEXT, alert_late_at TEXT,
  late INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS status_log(id INTEGER PRIMARY KEY, request_id INTEGER, from_status TEXT, to_status TEXT, at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS maps(
  id INTEGER PRIMARY KEY, request_id INTEGER, built_at TEXT, pdf_path TEXT, file_token TEXT, facility_ids TEXT,
  building_types TEXT, area TEXT, widened TEXT, qa TEXT);
CREATE TABLE IF NOT EXISTS facilities(
  id TEXT PRIMARY KEY, name TEXT, address TEXT, city TEXT, category TEXT, employees INTEGER, domain TEXT,
  norm_domain TEXT, norm_address TEXT, source TEXT, flags TEXT, last_contacted_at TEXT, added_at TEXT);
CREATE TABLE IF NOT EXISTS suppression(kind TEXT, value TEXT, reason TEXT, added_at TEXT, PRIMARY KEY(kind, value));
CREATE TABLE IF NOT EXISTS claims(facility_id TEXT, request_id INTEGER, claimed_at TEXT, expires_at TEXT, released_at TEXT);
CREATE TABLE IF NOT EXISTS emails(
  id INTEGER PRIMARY KEY, request_id INTEGER, kind TEXT, created_at TEXT, state TEXT, to_addr TEXT,
  intended_to TEXT, subject TEXT, body TEXT, attachment_url TEXT, message_id TEXT, sent_at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, at TEXT, kind TEXT, request_id INTEGER, text TEXT, delivered TEXT);
"""


def connect(cfg):
    con = sqlite3.connect(cfg.db_path, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def log_error(cfg, request_id, step, exc):
    """Errors are logged by request number only: emails, URLs and tokens are masked."""
    msg = str(exc)
    msg = re.sub(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+", "<email>", msg)
    msg = re.sub(r"https?://\S+", "<url>", msg)
    msg = re.sub(r"(?i)(bearer|token|key)[=: ]+\S+", r"\1 <hidden>", msg)
    with open(os.path.join(cfg.data_dir, "errors.log"), "a") as fh:
        fh.write(f"{iso(now())} request={request_id} step={step} {type(exc).__name__}: {msg[:300]}\n")


def set_status(con, rid, to, note="", **cols):
    assert to in STATUSES, to
    row = con.execute("SELECT status FROM map_requests WHERE id=?", (rid,)).fetchone()
    cols["updated_at"] = iso(now())
    con.execute(f"UPDATE map_requests SET status=?, {', '.join(f'{k}=?' for k in cols)} WHERE id=?",
                [to, *cols.values(), rid])
    con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                (rid, row["status"] if row else None, to, iso(now()), note))
    con.commit()


def note(con, rid, text):
    st = con.execute("SELECT status FROM map_requests WHERE id=?", (rid,)).fetchone()["status"]
    con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                (rid, st, st, iso(now()), text))
    con.commit()

# ---------------------------------------------------------------- intake

ALIASES = {
    "map_request_id": ("id", "map_request_id", "MapRequest_id", "submission_id", "_id"),
    "created_at": ("created_at", "createdAt", "created_date", "submitted_at"),
    "first_name": ("first_name", "firstName", "first name"),
    "email": ("work_email", "email", "Email", "workEmail"),
    "company": ("company_name", "company", "companyName"),
    "website": ("company_website", "website", "companyWebsite", "url"),
    "city": ("city", "City"),
    "service_area": ("service_area", "serviceArea", "areas_served"),
    "consent_text": ("consent_text", "consentText"),
    "consent": ("consent_to_contact", "consent", "consentToContact"),
}


def pick(row, key):
    for k in ALIASES[key]:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def truthy(v):
    return v is True or str(v).strip().lower() in ("true", "yes", "1", "on", "checked", "agreed")


def normalize(row):
    data = row.get("data") if isinstance(row.get("data"), dict) else row   # Buildy may wrap the record
    out = {k: pick(data, k) for k in ALIASES}
    out["email"] = (str(out["email"] or "")).strip().lower()
    out["consent"] = truthy(out["consent"])
    for k in ("first_name", "company", "website", "city", "service_area", "consent_text"):
        out[k] = str(out[k]).strip() if out[k] is not None else None
    return out


def ingest(cfg, con, row, channel):
    """Store one MapRequest. Dedupe by MapRequest id; same email within 30 days updates the existing request."""
    r = normalize(row)
    mid = str(r["map_request_id"] or "").strip()
    if not mid:
        return {"result": "rejected", "reason": "no MapRequest id"}
    if con.execute("SELECT 1 FROM submissions WHERE map_request_id=?", (mid,)).fetchone():
        return {"map_request_id": mid, "result": "duplicate id, ignored"}
    received = now()
    created = parse(r["created_at"]) or received
    sub = con.execute("INSERT INTO submissions(map_request_id, channel, received_at, payload) VALUES(?,?,?,?)",
                      (mid, channel, iso(received), json.dumps(row, sort_keys=True))).lastrowid

    if r["email"]:
        prev = con.execute("SELECT * FROM map_requests WHERE email=? ORDER BY id DESC LIMIT 1", (r["email"],)).fetchone()
        if prev and created - parse(prev["received_at"]) <= timedelta(days=REPEAT_WINDOW_DAYS):
            upd = {k: r[k] for k in ("first_name", "company", "website", "city", "service_area", "consent_text")
                   if r[k] and r[k] != prev[k]}
            if r["consent"] and not prev["consent"]:
                upd["consent"] = 1
            if upd:
                con.execute(f"UPDATE map_requests SET {', '.join(f'{k}=?' for k in upd)} WHERE id=?", [*upd.values(), prev["id"]])
            con.execute("UPDATE submissions SET request_id=? WHERE id=?", (prev["id"], sub))
            con.commit()
            note(con, prev["id"], f"repeat submission {mid} within {REPEAT_WINDOW_DAYS} days"
                 + (f"; updated {', '.join(upd)}" if upd else "; no changes"))
            if upd and (prev["status"] in ("needs_info", "queued") or
                        (prev["status"] == "failed" and prev["last_error"] == "no consent" and upd.get("consent"))):
                triage(cfg, con, prev["id"], rerun=prev["status"] != "failed")
            elif upd and prev["status"] in ("ready", "needs_review") and {"website", "service_area"} & set(upd):
                set_status(con, prev["id"], "needs_review", "requester changed website or service area after the "
                           "map was built: requeue to rebuild", qa_result="requester details changed")
            return {"map_request_id": mid, "result": f"updated request {prev['id']}"}

    rid = con.execute(
        "INSERT INTO map_requests(map_request_id, received_at, due_at, company, first_name, email, website, city, "
        "service_area, consent, consent_text) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (mid, iso(received), iso(add_business_days(received, 2)), r["company"], r["first_name"], r["email"],
         r["website"], r["city"], r["service_area"], 1 if r["consent"] else 0, r["consent_text"])).lastrowid
    con.execute("UPDATE submissions SET request_id=? WHERE id=?", (rid, sub))
    set_status(con, rid, "received", f"MapRequest {mid} via {channel}")
    return {"map_request_id": mid, "result": f"request {rid}", **triage(cfg, con, rid)}


def is_suppressed(con, email):
    return con.execute("SELECT reason FROM suppression WHERE (kind='email' AND value=?) OR (kind='domain' AND value=?)",
                       (email, email.split("@")[-1])).fetchone()


def triage(cfg, con, rid, rerun=False):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    if not r["consent"]:
        set_status(con, rid, "failed", "rejected: no consent to contact", last_error="no consent")
        return {"status": "failed", "reason": "no consent"}
    if not EMAIL_RE.match(r["email"] or ""):
        set_status(con, rid, "failed", "rejected: invalid email format", last_error="invalid email format")
        return {"status": "failed", "reason": "invalid email format"}
    if is_suppressed(con, r["email"]):
        set_status(con, rid, "failed", "rejected: address is on the suppression list", last_error="suppressed")
        return {"status": "failed", "reason": "suppressed"}
    if not rerun:
        draft_receipt(cfg, con, rid)
    missing = [k for k in ("website", "service_area") if not (r[k] or "").strip()]
    if missing:
        set_status(con, rid, "needs_info", f"missing {', '.join(missing)}", last_error=f"missing {', '.join(missing)}")
        return {"status": "needs_info", "reason": f"missing {', '.join(missing)}"}
    set_status(con, rid, "queued", "intake checks passed", last_error=None)
    return {"status": "queued"}

# ---------------------------------------------------------------- email drafts

def signature(cfg):
    s = read_settings(cfg)
    return (f"{s.get('sender_name', 'Joe George')}\n{s.get('company_name', 'TeamAir AI')}\n"
            f"{s.get('mailing_address', 'Box 1532, Camrose, AB T4V 1X4, Canada')}\n"
            "Reply 'stop' and you won't hear from us again.")


def read_settings(cfg):
    try:
        from render_contract_map import read_settings as rs
        return rs(cfg.settings_file)
    except Exception:
        return {}


def add_email(cfg, con, rid, kind, subject, body, attachment_url=None):
    r = con.execute("SELECT email FROM map_requests WHERE id=?", (rid,)).fetchone()
    to = cfg.recipient(r["email"])
    if cfg.mode != "live":
        subject = f"[TEST for {r['email']}] {subject}"
    con.execute("INSERT INTO emails(request_id, kind, created_at, state, to_addr, intended_to, subject, body, attachment_url) "
                "VALUES(?,?,?,?,?,?,?,?,?)", (rid, kind, iso(now()), "queued", to, r["email"], subject, body, attachment_url))
    con.commit()


def draft_receipt(cfg, con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    due = parse(r["due_at"])
    body = (f"Hi {r['first_name'] or 'there'},\n\nThanks, your request came through. Your Dallas Contract Map for "
            f"{r['company'] or 'your company'} will be in your inbox by {due:%A, %B} {due.day}.\n\n{signature(cfg)}")
    add_email(cfg, con, rid, "receipt", f"Your Dallas Contract Map is due {due:%b} {due.day}", body)


def draft_map_email(cfg, con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    m = con.execute("SELECT * FROM maps WHERE id=?", (r["map_id"],)).fetchone()
    widened = json.loads(m["widened"] or "[]")
    extra = ("\n\nTo reach 25 good fits we " + "; ".join(widened) + ". Those rows are marked on the map.") if widened else ""
    body = (f"Hi {r['first_name'] or 'there'},\n\nHere's your Dallas Contract Map for {r['company']}: 25 facilities in "
            f"{json.loads(m['area'])['label']} that match the buildings you clean, the role that usually signs the "
            f"cleaning contract at each, and a sample priced bid. The bid is an example, not a quote.{extra}\n\n"
            f"Map (PDF): {map_url(cfg, m)}\n\nIf you'd like help going after any of them, just reply.\n\n{signature(cfg)}")
    return f"Your Dallas Contract Map, {r['company']}", body, map_url(cfg, m)


def map_url(cfg, m):
    return f"{cfg.public_url.rstrip('/')}/files/{m['file_token']}.pdf"

# ---------------------------------------------------------------- geography

PLACES = {  # city centres (lat, lon); a facility counts as inside a city when its address city matches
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
    "the colony": (33.0807, -96.8928), "flower mound": (33.0146, -97.0970), "north richland hills": (32.8343, -97.2289),
    "haltom city": (32.7996, -97.2692), "colleyville": (32.8809, -97.1550), "mansfield": (32.5632, -97.1417),
    "burleson": (32.5421, -97.3208), "little elm": (33.1626, -96.9375), "prosper": (33.2362, -96.8011),
    "sachse": (32.9762, -96.5953), "murphy": (33.0151, -96.6131), "balch springs": (32.7287, -96.6228),
    "sunnyvale": (32.7965, -96.5608), "seagoville": (32.6393, -96.5383), "glenn heights": (32.5487, -96.8569),
    "red oak": (32.5176, -96.8044), "midlothian": (32.4824, -96.9945), "waxahachie": (32.3866, -96.8483),
    "forney": (32.7482, -96.4719), "saginaw": (32.8601, -97.3639), "watauga": (32.8579, -97.2547),
    "benbrook": (32.6732, -97.4606), "white settlement": (32.7596, -97.4583), "azle": (32.8957, -97.5459),
    "trophy club": (33.0040, -97.1836), "roanoke": (33.0040, -97.2258), "corinth": (33.1540, -97.0647),
    "highland village": (33.0918, -97.0466),
}
METRO = ("dfw", "dallas-fort worth", "dallas fort worth", "metroplex", "north texas", "dfw metroplex")


def miles(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def cities_within(centres, radius):
    return {c for c, p in PLACES.items() if any(miles(p, q) <= radius for q in centres)}


def parse_area(text):
    """'Plano, Allen and McKinney' | 'within 10 miles of Dallas' | 'all of DFW'. Returns
    {"cities": [...], "label": str, "radius": float|None, "centres": [...]}. Raises ValueError when unclear."""
    t = (text or "").lower().strip()
    if any(m in t for m in METRO):
        return {"cities": sorted(PLACES), "label": "Dallas-Fort Worth", "radius": None, "centres": []}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:mi|mile|miles)\b[^a-z]*(?:radius\s*)?(?:of|from|around)?\s*([a-z .'-]+)", t)
    if m:
        place = re.sub(r",?\s*(tx|texas)\s*$", "", m.group(2).strip(" .,"))
        if place in PLACES:
            r = float(m.group(1))
            if r < 1 or r > 60:
                raise ValueError("radius outside 1-60 miles")
            cs = cities_within([PLACES[place]], r) | {place}
            return {"cities": sorted(cs), "label": f"{r:g} miles of {place.title()}", "radius": r, "centres": [place]}
    t = t.replace("&", ",").replace(" and ", ",").replace(";", ",").replace("/", ",")
    parts = [re.sub(r"\s*(tx|texas)$", "", re.sub(r"^(the city of|city of|greater)\s+", "", p.strip(" .")))
             for p in t.split(",") if p.strip(" .")]
    known = [p for p in parts if p in PLACES]
    unknown = [p for p in parts if p not in PLACES]
    if not known:
        raise ValueError("service area not recognised as DFW cities")
    if unknown:
        raise ValueError(f"service area includes places I can't place: {', '.join(unknown)}")
    return {"cities": sorted(set(known)), "label": ", ".join(p.title() for p in known), "radius": None, "centres": known}

# ---------------------------------------------------------------- facilities and pool

CATEGORY_WORDS = {
    "medical": r"medical|clinic|healthcare|physician|urgent care|surgery center|surgical",
    "dental": r"dental|dentist|orthodont",
    "office": r"\boffices?\b|corporate|business park|office building",
    "school": r"\bschools?\b|education|campus|classroom|academy",
    "daycare": r"daycare|day care|child ?care|preschool|early learning",
    "church": r"church|worship|ministr",
    "warehouse": r"warehouse|industrial|distribution center|manufactur",
    "retail": r"retail|showroom|storefront",
    "gym": r"\bgym|fitness|athletic club",
    "property": r"property manag|\bhoa\b|apartment|multifamily|common areas?",
}
ADJACENT = {"medical": ["dental", "office"], "dental": ["medical", "office"], "office": ["medical", "property"],
            "school": ["daycare", "church"], "daycare": ["school", "church"], "church": ["school", "daycare"],
            "warehouse": ["retail", "office"], "retail": ["gym", "office"], "gym": ["retail", "office"],
            "property": ["office", "retail"]}
TITLES = {"medical": "Practice administrator", "dental": "Office manager", "office": "Property or facilities manager",
          "school": "Business manager or facilities director", "daycare": "Center director",
          "church": "Church administrator", "warehouse": "Operations or facilities manager",
          "retail": "Store or district manager", "gym": "General manager", "property": "Property manager"}
LABELS = {"medical": "medical office", "dental": "dental office", "office": "office", "school": "school",
          "daycare": "child care center", "church": "church", "warehouse": "warehouse", "retail": "retail store",
          "gym": "fitness center", "property": "managed property"}
EXCLUDE = re.compile(r"staffing|recruit|temp agency|employment agency|virtual office|remote[- ]only|fully remote|"
                     r"registered agent|mailbox", re.I)


def norm_domain(d):
    d = (d or "").lower().strip()
    d = re.sub(r"^https?://", "", d).split("/")[0].removeprefix("www.")
    return d or None


def norm_address(a):
    a = (a or "").lower()
    for k, v in {r"\bstreet\b": "st", r"\bavenue\b": "ave", r"\broad\b": "rd", r"\bboulevard\b": "blvd",
                 r"\bdrive\b": "dr", r"\bsuite\b": "ste", r"\bparkway\b": "pkwy", r"\bfreeway\b": "fwy",
                 r"\bnorth\b": "n", r"\bsouth\b": "s", r"\beast\b": "e", r"\bwest\b": "w", r"#": "ste "}.items():
        a = re.sub(k, v, a)
    return re.sub(r"[^a-z0-9]+", " ", a).strip() or None


def import_facilities(con, rows):
    added, skipped = 0, []
    for f in rows:
        if not (f.get("name") and f.get("address") and f.get("city") and f.get("source")):
            skipped.append({"id": f.get("id"), "why": "needs name, street address, city and source"})
            continue
        city = f["city"].strip().lower()
        con.execute("INSERT OR REPLACE INTO facilities(id, name, address, city, category, employees, domain, norm_domain, "
                    "norm_address, source, flags, last_contacted_at, added_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(f["id"]), f["name"].strip(), f["address"].strip(), city, f.get("category"), f.get("employees"),
                     f.get("domain"), norm_domain(f.get("domain")), norm_address(f["address"]), f["source"],
                     f.get("flags", ""), f.get("last_contacted_at"), iso(now())))
        added += 1
    con.commit()
    return {"imported": added, "skipped": skipped, "pool_size": con.execute("SELECT COUNT(*) FROM facilities").fetchone()[0]}


def active_claim(con, fid, rid=None):
    q = "SELECT request_id FROM claims WHERE facility_id=? AND released_at IS NULL AND expires_at>?"
    rows = con.execute(q, (fid, iso(now()))).fetchall()
    return [r["request_id"] for r in rows if r["request_id"] != rid]


def claimed_twin(con, f, rid=None):
    """The same place listed under another id (same normalized domain or address) and claimed by another request."""
    return con.execute(
        "SELECT 1 FROM claims c JOIN facilities x ON x.id=c.facility_id WHERE c.released_at IS NULL AND c.expires_at>? "
        "AND c.request_id IS NOT ? AND x.id!=? AND ((x.norm_domain IS NOT NULL AND x.norm_domain=?) OR "
        "(x.norm_address IS NOT NULL AND x.norm_address=?))",
        (iso(now()), rid, f["id"], f["norm_domain"], f["norm_address"])).fetchone()


def eligible(con, f, rid=None):
    """Returns '' when the facility may go on a map for request rid, else the reason it can't."""
    if not (f["employees"] and 11 <= int(f["employees"]) <= 200):
        return "size"
    if EXCLUDE.search(f"{f['name']} {f['flags'] or ''}") or "remote" in (f["flags"] or "").lower():
        return "staffing/remote"
    if con.execute("SELECT 1 FROM suppression WHERE (kind='facility' AND value=?) OR (kind='domain' AND value=?) "
                   "OR (kind='address' AND value=?)", (f["id"], f["norm_domain"] or "~", f["norm_address"] or "~")).fetchone():
        return "suppressed"
    if f["last_contacted_at"] and parse(f["last_contacted_at"]) > now() - timedelta(days=COOLDOWN_DAYS):
        return "contact cooldown"
    if active_claim(con, f["id"], rid) or claimed_twin(con, f, rid):
        return "claimed"
    if not f["source"]:
        return "no source"
    return ""


def select(con, rid, area, types):
    pool = [f for f in con.execute("SELECT * FROM facilities") if not eligible(con, f, rid)]
    stated = set(area["cities"])
    centres = [PLACES[c] for c in (area["centres"] or area["cities"])]
    widened, cities, cats = [], set(stated), list(types)

    def pick(cities, cats):
        rows = [f for f in pool if f["city"] in cities and f["category"] in cats]
        rows.sort(key=lambda f: (f["city"] not in stated, cats.index(f["category"]),
                                 min(miles(PLACES.get(f["city"], centres[0]), c) for c in centres), f["name"]))
        out, seen_d, seen_a = [], set(), set()
        for f in rows:                         # dedupe by normalized domain and address
            if (f["norm_domain"] and f["norm_domain"] in seen_d) or (f["norm_address"] and f["norm_address"] in seen_a):
                continue
            seen_d.add(f["norm_domain"]); seen_a.add(f["norm_address"])
            out.append(f)
        return out

    rows = pick(cities, cats)
    base_r, steps = area["radius"] or 0, []
    for step in (5, 10, 15):
        if len(rows) >= 25 or area["label"] == "Dallas-Fort Worth":
            break
        new = cities_within(centres, base_r + step) - cities
        if new:
            cities |= new
            rows = pick(cities, cats)
            steps.append(("city", new, f"widened the radius by {step} miles"))
    for t in types:
        for adj in ADJACENT.get(t, []):
            if len(rows) < 25 and adj not in cats:
                cats.append(adj)
                rows = pick(cities, cats)
                steps.append(("type", {adj}, f"added a nearby building type: {LABELS[adj]}s"))
    rows = rows[:25]
    used_c, used_t = {f["city"] for f in rows}, {f["category"] for f in rows}
    for kind, vals, text in steps:            # name only the widening that put rows on the map
        hit = vals & (used_c if kind == "city" else used_t)
        if hit:
            widened.append(text + (f", adding {', '.join(sorted(c.title() for c in hit))}" if kind == "city" else ""))
    return rows, widened, sorted(cities), cats


def site_text(url, fixtures=None):
    host = urllib.parse.urlparse(url if "//" in url else "https://" + url).netloc.lower().removeprefix("www.")
    if fixtures is not None:
        if host not in fixtures:
            raise ValueError("website not readable")
        return fixtures[host]
    from site_contacts import fetch, visible_text
    texts = []
    for path in ("", "/services", "/about", "/commercial-cleaning"):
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
        found.remove("office")
    return found[:3]

# ---------------------------------------------------------------- build, QA

CLAIM_WORDS = re.compile(r"\bour clients\b|\bwe helped\b|\bcase stud|\btestimonial|\bproven results\b|"
                         r"\bguaranteed? (?:leads|results|accounts|contracts)\b|\b\d+% (?:more|increase|growth)\b", re.I)


def bid_block():
    base = os.path.join(ROOT, "examples", "contract-map-sample")
    bid = json.load(open(os.path.join(base, "sample-contract-map.json")))["bid"]
    bid["title"] = "Example bid: " + bid["title"]
    for o in bid["options"]:
        o["walkthrough"] = os.path.join(base, "estimates", os.path.basename(o["walkthrough"]))
    return bid


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', "", s or "").strip()[:80] or "Company"


def release_claims(con, rid):
    con.execute("UPDATE claims SET released_at=? WHERE request_id=? AND released_at IS NULL", (iso(now()), rid))
    con.commit()


def build(cfg, con, rid, fixtures=None):
    req = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    set_status(con, rid, "building", "build started")
    release_claims(con, rid)                      # a rebuild gives back the previous map's facilities first
    try:
        area = parse_area(req["service_area"])
    except ValueError as e:
        set_status(con, rid, "needs_info", f"service area: {e}", last_error=f"service area: {e}")
        return {"id": rid, "status": "needs_info", "reason": str(e)}
    try:
        types = building_types(site_text(req["website"], fixtures))
    except Exception as e:
        log_error(cfg, rid, "website", e)
        set_status(con, rid, "needs_info", "website could not be read", last_error="website unreadable")
        return {"id": rid, "status": "needs_info", "reason": "website unreadable"}
    if not types:
        set_status(con, rid, "needs_info", "no building types found on the website", last_error="building types unclear")
        return {"id": rid, "status": "needs_info", "reason": "building types unclear"}

    rows, widened, cities, cats = select(con, rid, area, types)
    stated = set(area["cities"])
    facs = [{"name": f["name"], "address": f["address"], "area": f["city"].title(),
             "decision_maker": TITLES.get(f["category"], ""),
             "why": (f"{LABELS[f['category']].capitalize()}, ~{f['employees']} staff"
                     + (", outside stated area" if f["city"] not in stated else "")
                     + (", nearby type" if f["category"] not in types else ""))[:60],
             "source": f["source"]} for f in rows]
    desc = f"commercial cleaning in {area['label']}, focused on {', '.join(LABELS[t] + 's' for t in types)}"
    if widened:
        desc += ". To reach 25 good fits we " + "; ".join(widened)
    m = {"mode": "real", "market": "Dallas", "contractor": req["company"] or "Your company", "contractor_description": desc,
         "facilities": facs or [{"name": "-", "decision_maker": "-"}], "total_facilities": 25, "bid": bid_block()}
    outdir = os.path.join(cfg.data_dir, "maps", f"request-{rid}")
    os.makedirs(outdir, exist_ok=True)
    json.dump(m, open(os.path.join(outdir, "map.json"), "w"), indent=2)
    res = subprocess.run([sys.executable, os.path.join(SCRIPTS, "render_contract_map.py"), os.path.join(outdir, "map.json"),
                          "--settings", cfg.settings_file], capture_output=True, text=True)
    if res.returncode:
        log_error(cfg, rid, "render", RuntimeError(res.stderr[-300:]))
        set_status(con, rid, "failed", "render failed", last_error="render failed")
        return {"id": rid, "status": "failed", "reason": "render failed"}
    out = json.loads(res.stdout.strip().splitlines()[-1])
    pdf = os.path.join(outdir, f"Dallas Contract Map - {safe_name(req['company'])}.pdf")
    if out.get("pdf"):
        shutil.move(out["pdf"], pdf)
    html = open(out["html"], encoding="utf-8").read()

    problems = qa(con, rid, area, cities, rows, html, widened)
    if not out.get("pdf"):
        problems.append("no PDF renderer available")
    if not cfg.bid_confirmed:
        problems.append("sample bid assumptions not confirmed by Joe (BID_ASSUMPTIONS_CONFIRMED)")
    mid = con.execute("INSERT INTO maps(request_id, built_at, pdf_path, file_token, facility_ids, building_types, area, "
                      "widened, qa) VALUES(?,?,?,?,?,?,?,?,?)",
                      (rid, iso(now()), pdf, secrets.token_urlsafe(24), json.dumps([f["id"] for f in rows]),
                       json.dumps(types), json.dumps(area), json.dumps(widened), json.dumps(problems))).lastrowid
    exp = iso(now() + timedelta(days=CLAIM_DAYS))
    for f in rows:                                 # reserve the 25 for this request for 90 days
        con.execute("INSERT INTO claims(facility_id, request_id, claimed_at, expires_at) VALUES(?,?,?,?)",
                    (f["id"], rid, iso(now()), exp))
    con.commit()
    qa_text = "pass" if not problems else "; ".join(problems)
    nt = ("; ".join(widened) + ". " if widened else "") + f"QA: {qa_text}"
    if problems:
        set_status(con, rid, "needs_review", nt, map_id=mid, qa_result=qa_text, last_error=None)
    else:
        set_status(con, rid, "ready", nt + "; waiting for Joe's approval", map_id=mid, qa_result=qa_text, last_error=None)
    return {"id": rid, "status": "needs_review" if problems else "ready", "rows": len(rows), "types": types,
            "widened": widened, "qa": qa_text, "pdf": pdf}


def qa(con, rid, area, cities, rows, html, widened):
    p = []
    if len(rows) != 25:
        p.append(f"{len(rows)} rows, need exactly 25 (never padded)")
    ids = [f["id"] for f in rows]
    if len(set(ids)) != len(ids) or len({f["norm_address"] for f in rows}) != len(rows) or \
       len({f["norm_domain"] for f in rows if f["norm_domain"]}) != len([f for f in rows if f["norm_domain"]]):
        p.append("duplicate facilities (id, address or domain)")
    for f in rows:
        if active_claim(con, f["id"], rid) or claimed_twin(con, f, rid):
            p.append(f"{f['id']} is claimed by another request")
        if not f["source"]:
            p.append(f"{f['id']} has no source")
        if not TITLES.get(f["category"]):
            p.append(f"{f['id']} has no contract-signer role")
        if f["city"] not in area["cities"] and not (f["city"] in cities and widened):
            p.append(f"{f['id']} is outside the service area")
    text = re.sub(r"<[^>]+>", " ", html)
    if text.count("Source:") < len(rows):
        p.append("not every row shows its source on the map")
    if CLAIM_WORDS.search(text):
        p.append("map text contains a client or results claim")
    if "example" not in text.lower() or "not a quote" not in text.lower():
        p.append("sample bid not labeled as an example")
    return p

# ---------------------------------------------------------------- approval

def approve(cfg, con, rid, by):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    if not r or r["status"] != "ready":
        return {"ok": False, "reason": f"request {rid} is {r['status'] if r else 'missing'}, not ready"}
    if r["approved_by"]:
        return {"ok": True, "note": "already approved"}
    subject, body, url = draft_map_email(cfg, con, rid)
    con.execute("UPDATE map_requests SET approved_by=? WHERE id=?", (by, rid))
    con.commit()
    add_email(cfg, con, rid, "map", subject, body, url)
    note(con, rid, f"approved by {by}; map email queued")
    return {"ok": True}


def reject(cfg, con, rid, by, reason):
    release_claims(con, rid)
    set_status(con, rid, "needs_review", f"rejected by {by}: {reason}", qa_result=f"rejected: {reason}")
    return {"ok": True}

# ---------------------------------------------------------------- views and reports

def request_view(cfg, con, rid):
    r = con.execute("SELECT * FROM map_requests WHERE id=?", (rid,)).fetchone()
    if not r:
        return None
    m = con.execute("SELECT * FROM maps WHERE id=?", (r["map_id"],)).fetchone() if r["map_id"] else None
    draft = draft_map_email(cfg, con, rid) if m else None
    return {"request": {k: r[k] for k in r.keys()},
            "map": {"pdf_url": map_url(cfg, m), "widened": json.loads(m["widened"]), "qa": json.loads(m["qa"]),
                    "building_types": json.loads(m["building_types"])} if m else None,
            "map_email_draft": {"to": cfg.recipient(r["email"]), "subject": draft[0], "body": draft[1]} if draft else None,
            "emails": [dict(e) for e in con.execute("SELECT kind, state, to_addr, intended_to, subject, sent_at, message_id, "
                                                    "error FROM emails WHERE request_id=? ORDER BY id", (rid,))],
            "history": [dict(h) for h in con.execute("SELECT from_status, to_status, at, note FROM status_log "
                                                     "WHERE request_id=? ORDER BY id", (rid,))]}


def queue_view(cfg, con):
    return [{"id": r["id"], "company": r["company"], "status": r["status"], "due_at": r["due_at"], "late": bool(r["late"]),
             "qa": r["qa_result"], "approved_by": r["approved_by"], "email_check": r["email_check"]}
            for r in con.execute("SELECT * FROM map_requests WHERE status IN ('needs_review','ready','needs_info') "
                                 "OR (status='ready' AND sent_at IS NULL) ORDER BY due_at")]


def check_alerts(cfg, con):
    """1 business day before due_at, and again once due_at passes (marks the request late)."""
    out, t = [], now()
    for r in con.execute("SELECT * FROM map_requests WHERE status NOT IN ('sent','failed')").fetchall():
        due = parse(r["due_at"])
        if not r["alert_before_due_at"] and t >= add_business_days(due, -1):
            con.execute("UPDATE map_requests SET alert_before_due_at=? WHERE id=?", (iso(t), r["id"]))
            out.append(("due_soon", r["id"], f"Map request {r['id']} ({r['company']}) is due {due:%a %b %d %I:%M %p} "
                                              f"and is {r['status']}."))
        if not r["alert_late_at"] and t >= due:
            con.execute("UPDATE map_requests SET alert_late_at=?, late=1 WHERE id=?", (iso(t), r["id"]))
            con.execute("INSERT INTO status_log(request_id, from_status, to_status, at, note) VALUES(?,?,?,?,?)",
                        (r["id"], r["status"], r["status"], iso(t), "LATE: due_at passed"))
            out.append(("late", r["id"], f"LATE: map request {r['id']} ({r['company']}) passed its due time "
                                          f"{due:%a %b %d %I:%M %p} and is {r['status']}."))
    for kind, rid, text in out:
        con.execute("INSERT INTO alerts(at, kind, request_id, text) VALUES(?,?,?,?)", (iso(t), kind, rid, text))
    con.commit()
    return out


def reconcile(con, source_counts):
    """source_counts: {"buildy": n or None, "ghl_map_request_contacts": n or None}."""
    subs = con.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
    unlinked = con.execute("SELECT COUNT(*) FROM submissions WHERE request_id IS NULL").fetchone()[0]
    reqs = con.execute("SELECT COUNT(*) FROM map_requests").fetchone()[0]
    issues = []
    for name, n in source_counts.items():
        if n is None:
            issues.append(f"{name}: count not available")
        elif n != subs:
            issues.append(f"{name} has {n} submissions, pipeline has {subs}")
    if unlinked:
        issues.append(f"{unlinked} submissions not linked to a request")
    sent_req = con.execute("SELECT COUNT(*) FROM map_requests WHERE status='sent'").fetchone()[0]
    sent_mail = con.execute("SELECT COUNT(DISTINCT request_id) FROM emails WHERE kind='map' AND state='sent'").fetchone()[0]
    if sent_req != sent_mail:
        issues.append(f"{sent_req} requests marked sent but {sent_mail} map emails sent")
    return {"pipeline_submissions": subs, "map_requests": reqs, "sources": source_counts, "issues": issues}


def daily_summary(con):
    c = {s: 0 for s in STATUSES}
    for r in con.execute("SELECT status, COUNT(*) n FROM map_requests GROUP BY status"):
        c[r["status"]] = r["n"]
    day = now().date().isoformat()
    return {"date": day,
            "received_today": con.execute("SELECT COUNT(*) FROM map_requests WHERE substr(received_at,1,10)=?", (day,)).fetchone()[0],
            "built_total": con.execute("SELECT COUNT(*) FROM maps").fetchone()[0],
            "awaiting_review": c["ready"] + c["needs_review"], "sent": c["sent"],
            "late_open": con.execute("SELECT COUNT(*) FROM map_requests WHERE late=1 AND status!='sent'").fetchone()[0],
            "needs_info": c["needs_info"], "failed": c["failed"], "by_status": c}


def weekly_report(con):
    since = iso(now() - timedelta(days=7))
    rows = con.execute("SELECT * FROM map_requests WHERE received_at>=?", (since,)).fetchall()
    sent = [r for r in rows if r["sent_at"]]
    hrs = [(parse(r["sent_at"]) - parse(r["received_at"])).total_seconds() / 3600 for r in sent]
    ok = [r for r in sent if parse(r["sent_at"]) <= parse(r["due_at"])]
    return {"week_ending": now().date().isoformat(), "requests": len(rows), "sent": len(sent),
            "avg_hours_to_send": round(sum(hrs) / len(hrs), 1) if hrs else None,
            "pct_sent_within_2_business_days": round(100 * len(ok) / len(rows), 1) if rows else None}


def pool_report(con):
    allf = con.execute("SELECT * FROM facilities").fetchall()
    matched = [f for f in allf if eligible(con, f) in ("", "claimed", "contact cooldown")]
    contacted = [f for f in matched if f["last_contacted_at"]]
    claimed = [f for f in matched if eligible(con, f) == "claimed"]     # includes the same place listed twice
    remaining = [f for f in matched if not eligible(con, f)]
    maps_30d = con.execute("SELECT COUNT(*) FROM maps WHERE built_at>=?", (iso(now() - timedelta(days=30)),)).fetchone()[0]
    per_month = maps_30d * 25
    by_city = {}
    for f in remaining:
        by_city[f["city"]] = by_city.get(f["city"], 0) + 1
    return {"pool_total": len(allf), "matched_pool": len(matched), "contacted": len(contacted),
            "claimed": len(claimed), "remaining": len(remaining),
            "maps_last_30_days": maps_30d,
            "months_of_supply": round(len(remaining) / per_month, 1) if per_month else None,
            "months_of_supply_note": None if per_month else "no maps built in the last 30 days; "
                                     f"at 1 map a week the remaining pool lasts {round(len(remaining) / 100, 1)} months",
            "remaining_by_city": dict(sorted(by_city.items(), key=lambda kv: -kv[1])[:15])}
