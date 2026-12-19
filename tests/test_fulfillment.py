"""End-to-end test of the map fulfillment service with fakes. Nothing real is contacted or sent.

Run:  python3 tests/test_fulfillment.py
Facilities here are synthetic and labelled FAKE; they never leave the temp folder.
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import urllib.request
from datetime import datetime, timedelta

TMP = tempfile.mkdtemp(prefix="mapfulfil-")
os.environ.update({"DATA_DIR": TMP, "MODE": "test", "SEND_ENABLED": "false", "WEBHOOK_TOKEN": "hooktoken-test-1234567890",
                   "ADMIN_TOKEN": "admintoken-test", "RUN_SCHEDULER": "false", "BID_ASSUMPTIONS_CONFIRMED": "true",
                   "PUBLIC_URL": "https://maps.example.test"})
for k in ("GHL_TOKEN", "MAILVERI_API_KEY", "SMTP_HOST", "SENDER_MAILBOX", "EMAIL_TRANSPORT"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fulfillment"))
import core          # noqa: E402
import integrations  # noqa: E402
import server        # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

CON = server.CON
FIX = {"brightclean.example": "Commercial cleaning for medical offices, clinics and healthcare practices. "
                              "Medical clinic cleaning, urgent care and physician offices.",
       "sparkle.example": "We clean medical clinics and healthcare facilities. Medical office cleaning specialists."}
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  -- {detail}" if detail and not cond else ""))


def fake_pool():
    rows, n = [], 0
    def add(city, count, cat="medical", **kw):
        nonlocal n
        for _ in range(count):
            n += 1
            rows.append({"id": f"fake-{n}", "name": f"FAKE {cat.title()} Facility {n}", "address": f"{100 + n} Test Street",
                         "city": city, "category": cat, "employees": 40, "domain": f"fake{n}.example",
                         "source": "FAKE test fixture", **kw})
    add("Plano", 30)
    add("Richardson", 15); add("Allen", 12)
    add("Plano", 1, flags="staffing agency")                      # excluded: staffing
    add("Plano", 1, employees=5)                                   # excluded: size
    add("Plano", 1, last_contacted_at=core.iso(core.now()))        # excluded: cooldown
    rows.append({**rows[0], "id": "fake-dup", "address": "101 test st"})   # same address as fake-1 once normalized
    rows.append({"id": "fake-nosource", "name": "FAKE no source", "address": "1 Nowhere Rd", "city": "Plano",
                 "category": "medical", "employees": 40})                   # rejected at import
    return rows


class FakeVeri:
    enabled = True
    def __init__(self, status="VALID"):
        self.status, self.calls = status, []
    def verify(self, email):
        self.calls.append(email); return self.status


class FakeSMTP:
    def __init__(self):
        self.sent = []
    def send(self, sender, to, subject, text, attachment_path=None):
        self.sent.append({"to": to, "subject": subject, "attachment": attachment_path}); return f"fake-{len(self.sent)}"


def http(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
HOOK = "/hooks/map-request/" + os.environ["WEBHOOK_TOKEN"]
ADM = os.environ["ADMIN_TOKEN"]

# ---------------------------------------------------------------- business days
c = core.TZ
check("due: Fri 3pm -> Tue 3pm", core.add_business_days(datetime(2026, 12, 18, 15, tzinfo=c), 2) == datetime(2026, 12, 22, 15, tzinfo=c))
check("due: Dec 24 -> Tue Dec 29 (Christmas)", core.add_business_days(datetime(2026, 12, 24, 10, tzinfo=c), 2).date().isoformat() == "2026-12-29")
check("due: Saturday -> clock starts Mon 8am -> Wed 8am", core.add_business_days(datetime(2026, 12, 19, 20, tzinfo=c), 2) == datetime(2026, 12, 23, 8, tzinfo=c))

# ---------------------------------------------------------------- pool import
s, b = http("POST", "/admin/facilities", fake_pool(), ADM)
imp = json.loads(b)
check("import rejects a row without a source", s == 200 and len(imp["skipped"]) == 1, b)
check("admin requires token", http("GET", "/admin/queue")[0] == 401)
check("wrong webhook token is 404", http("POST", "/hooks/map-request/wrong", {"id": "x"})[0] == 404)

# ---------------------------------------------------------------- intake via webhook (Buildy field names)
req_a = {"id": "mr-001", "created_at": core.iso(core.now()), "first_name": "Dana", "work_email": "Dana@BrightClean.example",
         "company_name": "BrightClean Co", "company_website": "https://brightclean.example", "city": "Plano",
         "service_area": "Plano", "consent_text": "I agree to be contacted", "consent_to_contact": True}
s, b = http("POST", HOOK, req_a)
res = json.loads(b)
check("webhook accepts Buildy MapRequest", s == 200 and res["results"][0]["status"] == "queued", b)
check("webhook reply carries no personal data", b"brightclean" not in b.lower() and b"dana" not in b.lower())
s, b = http("POST", HOOK, {"data": req_a})
check("duplicate MapRequest id ignored", "duplicate" in json.loads(b)["results"][0]["result"])
row = CON.execute("SELECT * FROM map_requests WHERE map_request_id='mr-001'").fetchone()
check("tracking row has the spec fields", all(row[k] is not None for k in ("received_at", "due_at", "company", "email", "website",
                                                                          "city", "service_area", "consent", "status")))
check("email stored lower-case", row["email"] == "dana@brightclean.example")
RA = row["id"]

http("POST", HOOK, {**req_a, "id": "mr-002", "service_area": "Plano"})
check("same email within 30 days updates, no new request",
      CON.execute("SELECT COUNT(*) FROM map_requests WHERE email='dana@brightclean.example'").fetchone()[0] == 1)

http("POST", HOOK, {"id": "mr-003", "work_email": "x@noconsent.example", "company_website": "a.example", "service_area": "Plano",
                    "consent_to_contact": False})
check("no consent -> failed", CON.execute("SELECT status FROM map_requests WHERE map_request_id='mr-003'").fetchone()[0] == "failed")
http("POST", HOOK, {"id": "mr-004", "work_email": "lee@sparkle.example", "first_name": "Lee", "company_name": "Sparkle Janitorial",
                    "consent_to_contact": "yes"})
r4 = CON.execute("SELECT * FROM map_requests WHERE map_request_id='mr-004'").fetchone()
check("missing website/area -> needs_info", r4["status"] == "needs_info")
http("POST", HOOK, {"id": "mr-005", "work_email": "lee@sparkle.example", "company_website": "sparkle.example",
                    "service_area": "Plano", "consent_to_contact": "yes"})
check("repeat with missing info fills it and requeues",
      CON.execute("SELECT status FROM map_requests WHERE id=?", (r4["id"],)).fetchone()[0] == "queued")
RB = r4["id"]

# ---------------------------------------------------------------- build (scheduler tick with website fixtures)
out = server.tick(fixtures=FIX)
built = {x["id"]: x for x in out["built"]}
a, bb = built.get(RA, {}), built.get(RB, {})
check("map A: 25 rows, QA pass, ready", a.get("rows") == 25 and a.get("qa") == "pass" and a.get("status") == "ready", a)
check("map A: no widening needed", a.get("widened") == [], a)
check("map A PDF exists", os.path.exists(a.get("pdf", "")), a.get("pdf"))
check("map B: 25 rows, QA pass, ready", bb.get("rows") == 25 and bb.get("qa") == "pass" and bb.get("status") == "ready", bb)
check("map B widened the radius and says so", any("radius" in w for w in bb.get("widened", [])), bb.get("widened"))
ma = set(json.loads(CON.execute("SELECT facility_ids FROM maps WHERE request_id=?", (RA,)).fetchone()[0]))
mb = set(json.loads(CON.execute("SELECT facility_ids FROM maps WHERE request_id=?", (RB,)).fetchone()[0]))
check("no facility on two active maps (90-day claim)", not (ma & mb))
check("exclusions held (staffing, size, cooldown)", not ({"fake-58", "fake-59", "fake-60"} & (ma | mb)), sorted(ma | mb))
check("same place under two ids never on two maps", not ({"fake-1", "fake-dup"} <= (ma | mb)), sorted(ma | mb))
check("emails: receipts queued in test mode to the test inbox only",
      all(e["to_addr"] == "joeygeorge500@gmail.com" for e in CON.execute("SELECT to_addr FROM emails")))
hist = [h["to_status"] for h in CON.execute("SELECT to_status FROM status_log WHERE request_id=? ORDER BY id", (RA,))]
check("status log: received -> queued -> building -> ready", hist[:1] == ["received"] and "queued" in hist and
      "building" in hist and hist[-1] == "ready", hist)

# ---------------------------------------------------------------- review view, file link
s, b = http("GET", f"/admin/request/{RA}", token=ADM)
v = json.loads(b)
check("review view shows map link and email draft", v["map"]["pdf_url"].startswith("https://maps.example.test/files/")
      and v["map_email_draft"]["to"] == "joeygeorge500@gmail.com", v.get("map"))
tok = v["map"]["pdf_url"].rsplit("/", 1)[1]
s, b = http("GET", f"/files/{tok}")
check("PDF served by unguessable link", s == 200 and b[:4] == b"%PDF")

# ---------------------------------------------------------------- nothing goes out before approval / while sending is off
out = server.tick(fixtures=FIX)
check("sending off: emails held, none sent", all(e["state"] == "held" for e in out["emails"]) and out["emails"], out["emails"])
check("ready maps wait for approval", CON.execute("SELECT status FROM map_requests WHERE id=?", (RA,)).fetchone()[0] == "ready")

s, b = http("POST", f"/admin/approve/{RA}", {"by": "Joe (chat yes)"}, ADM)
check("approve queues the map email", json.loads(b).get("ok") is True)
R3 = CON.execute("SELECT id FROM map_requests WHERE map_request_id='mr-003'").fetchone()[0]
check("approve on a non-ready request refused", json.loads(http("POST", f"/admin/approve/{R3}", {}, ADM)[1]).get("ok") is False)

# switch sending on with a fake transport + fake MailVeri
server.CFG.send_enabled, server.CFG.sender_mailbox = True, "joe@example-sender.test"
smtp, veri = FakeSMTP(), FakeVeri("VALID")
res = integrations.send_queued(server.CFG, CON, veri, ("smtp", smtp))
check("MailVeri checked before sending", "dana@brightclean.example" in veri.calls)
check("test mode: every message to joeygeorge500 only", smtp.sent and all(m["to"] == "joeygeorge500@gmail.com" for m in smtp.sent),
      [m["to"] for m in smtp.sent])
mapmail = [m for m in smtp.sent if m["attachment"]]
check("map email has the PDF attached and a TEST subject", len(mapmail) == 1 and mapmail[0]["subject"].startswith("[TEST for "))
check("request A status sent with sent_at", CON.execute("SELECT status, sent_at FROM map_requests WHERE id=?", (RA,)).fetchone()[0] == "sent")
check("request B (not approved) still ready", CON.execute("SELECT status FROM map_requests WHERE id=?", (RB,)).fetchone()[0] == "ready")

# invalid address blocks
CON.execute("UPDATE map_requests SET email_check='unchecked' WHERE id=?", (RB,)); CON.commit()
http("POST", f"/admin/approve/{RB}", {"by": "Joe"}, ADM)
res = integrations.send_queued(server.CFG, CON, FakeVeri("INVALID"), ("smtp", FakeSMTP()))
check("MailVeri INVALID blocks the email", any(x["state"] == "blocked" for x in res), res)
server.CFG.send_enabled, server.CFG.sender_mailbox = False, ""

# ---------------------------------------------------------------- alerts
http("POST", HOOK, {"id": "mr-006", "work_email": "pat@late.example", "company_name": "Late Co", "company_website": "late.example",
                    "service_area": "Dallas", "consent_to_contact": True})
rid = CON.execute("SELECT id FROM map_requests WHERE map_request_id='mr-006'").fetchone()[0]
CON.execute("UPDATE map_requests SET due_at=? WHERE id=?", (core.iso(core.now() - timedelta(hours=1)), rid)); CON.commit()
al = core.check_alerts(server.CFG, CON)
kinds = {k for k, r, _ in al if r == rid}
check("late request: due-soon and late alerts, marked late", kinds == {"due_soon", "late"} and
      CON.execute("SELECT late FROM map_requests WHERE id=?", (rid,)).fetchone()[0] == 1, kinds)
check("alerts not repeated", not [x for x in core.check_alerts(server.CFG, CON) if x[1] == rid])

# ---------------------------------------------------------------- reports
s, b = http("GET", "/admin/report/pool", token=ADM)
p = json.loads(b)
check("pool report fields", all(k in p for k in ("matched_pool", "contacted", "claimed", "remaining", "months_of_supply")), p)
check("pool counts add up", p["claimed"] == 51 and p["remaining"] == p["matched_pool"] - p["claimed"] - p["contacted"], p)
s, b = http("GET", "/admin/report/reconcile", token=ADM)
rc = json.loads(b)
check("reconcile flags Buildy count unavailable", any("buildy" in i for i in rc["issues"]), rc)
check("reconcile: Buildy count mismatch detected", core.reconcile(CON, {"buildy": 2})["issues"][0].startswith("buildy has 2"))

# ---------------------------------------------------------------- logs hold no personal data
log = open(os.path.join(TMP, "errors.log")).read() if os.path.exists(os.path.join(TMP, "errors.log")) else ""
check("error log has no email addresses", "@" not in log, log[-200:])

srv.shutdown()
print(f"\n{len(PASS)} passed, {len(FAIL)} failed  (data in {TMP})")
sys.exit(1 if FAIL else 0)
