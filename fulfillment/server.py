"""HTTP service + scheduler for Dallas Contract Map fulfillment.

  POST /hooks/map-request/<WEBHOOK_TOKEN>   Buildy posts each new MapRequest here (paste the full URL into MAP_WEBHOOK_URL)
  GET  /files/<token>.pdf                   a built map (unguessable link, used in the map email)
  GET  /health
  /admin/...                                Joe's controls, header "Authorization: Bearer <ADMIN_TOKEN>"
       GET queue | request/<id> | report/daily | report/weekly | report/pool | report/reconcile | alerts
       POST approve/<id> {"by": "..."} | reject/<id> {"reason"} | requeue/<id> | tick
       POST facilities [ ... ] | suppress {"kind","value","reason"} | contacted {"facility_ids": [...]}

Every 15 minutes: read GHL for map-request contacts (backup intake), build queued maps, pick up GHL approvals,
send what is allowed, raise alerts. 8:00 am Central on business days: daily summary + reconciliation.
Mondays 8:00 am: weekly report.
"""
import hmac
import json
import os
import re
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core            # noqa: E402
import integrations    # noqa: E402

CFG = core.Config()
LOCK = threading.Lock()
CON = core.connect(CFG)
WEBHOOK_TOKEN = core.env("WEBHOOK_TOKEN")
ADMIN_TOKEN = core.env("ADMIN_TOKEN")
MAX_BODY = 256 * 1024


def tick(fixtures=None):
    """One scheduler cycle. Safe to run any time."""
    out = {}
    with LOCK:
        ghl = integrations.GHL()
        if ghl.enabled and core.flag("GHL_POLL", "true"):
            try:
                got = []
                for cid, row in ghl.new_map_requests():
                    res = core.ingest(CFG, CON, row, "ghl-poll")
                    ghl.tag(cid, ["map-request-ingested"])
                    rid = re.search(r"request (\d+)", res.get("result", ""))
                    if rid:
                        CON.execute("UPDATE map_requests SET ghl_contact_id=? WHERE id=?", (cid, int(rid.group(1))))
                        CON.commit()
                    got.append(res.get("result"))
                out["ghl_intake"] = got
                for cid in ghl.approvals():
                    r = CON.execute("SELECT id FROM map_requests WHERE ghl_contact_id=? AND status='ready' "
                                    "AND approved_by IS NULL", (cid,)).fetchone()
                    if r:
                        out.setdefault("ghl_approvals", []).append(core.approve(CFG, CON, r["id"], "Joe (GHL tag)"))
            except Exception as exc:
                core.log_error(CFG, None, "ghl-poll", exc)
                out["ghl_intake"] = "error (see errors.log)"
        built = []
        for r in CON.execute("SELECT id FROM map_requests WHERE status='queued' ORDER BY due_at").fetchall():
            try:
                built.append(core.build(CFG, CON, r["id"], fixtures))
            except Exception as exc:
                core.log_error(CFG, r["id"], "build", exc)
                core.set_status(CON, r["id"], "failed", "build error", last_error="build error")
        out["built"] = built
        if CFG.auto_approve:
            for r in CON.execute("SELECT r.id FROM map_requests r JOIN maps m ON m.id=r.map_id WHERE r.status='ready' "
                                 "AND r.approved_by IS NULL AND m.widened='[]'").fetchall():
                core.approve(CFG, CON, r["id"], "auto-approve (QA passed)")
        out["emails"] = integrations.send_queued(CFG, CON)
        out["alerts"] = [a[2] for a in core.check_alerts(CFG, CON)]
        out["alert_delivery"] = integrations.deliver_alerts(CFG, CON)
    return out


def reconcile():
    ghl = integrations.GHL()
    counts = {"buildy": None}   # Buildy has no read API connected yet: see README "Open items"
    if ghl.enabled:
        try:
            counts["ghl_map_request_contacts"] = ghl.count_map_requests()
        except Exception as exc:
            core.log_error(CFG, None, "reconcile", exc)
            counts["ghl_map_request_contacts"] = None
    return core.reconcile(CON, counts)


def daily_job():
    with LOCK:
        s = core.daily_summary(CON)
        rec = reconcile()
        text = (f"Daily map summary {s['date']}: received {s['received_today']}, awaiting review {s['awaiting_review']}, "
                f"sent {s['sent']}, late {s['late_open']}, needs info {s['needs_info']}, failed {s['failed']}. "
                f"Reconciliation: {'; '.join(rec['issues']) or 'all counts match'}.")
        CON.execute("INSERT INTO alerts(at, kind, text) VALUES(?,?,?)", (core.iso(core.now()), "daily", text))
        if core.now().weekday() == 0:
            w = core.weekly_report(CON)
            p = core.pool_report(CON)
            CON.execute("INSERT INTO alerts(at, kind, text) VALUES(?,?,?)", (core.iso(core.now()), "weekly",
                        f"Weekly: {w['requests']} requests, {w['sent']} sent, average {w['avg_hours_to_send']} h to send, "
                        f"{w['pct_sent_within_2_business_days']}% within 2 business days. Pool: {p['remaining']} facilities "
                        f"left, {p['months_of_supply']} months of supply."))
        CON.commit()
        integrations.deliver_alerts(CFG, CON)


def scheduler():
    last_daily = None
    while True:
        try:
            tick()
            t = core.now()
            if t.hour >= 8 and last_daily != t.date() and core.is_business_day(t.date()):
                daily_job()
                last_daily = t.date()
        except Exception:
            core.log_error(CFG, None, "scheduler", RuntimeError(traceback.format_exc()[-300:]))
        time.sleep(int(core.env("TICK_SECONDS", "900")))


class Handler(BaseHTTPRequestHandler):
    server_version = "map-fulfillment"

    def log_message(self, fmt, *args):      # access log without query strings or tokens
        sys.stderr.write(f"{core.iso(core.now())} {self.command} {re.sub(r'/[A-Za-z0-9_-]{20,}', '/<token>', self.path)}\n")

    def reply(self, code, obj=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"null")

    def admin_ok(self):
        h = self.headers.get("Authorization", "")
        return bool(ADMIN_TOKEN) and hmac.compare_digest(h, f"Bearer {ADMIN_TOKEN}")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/health":
            return self.reply(200, {"ok": True, "mode": CFG.mode, "send_enabled": CFG.send_enabled})
        m = re.fullmatch(r"/files/([A-Za-z0-9_-]{20,})\.pdf", p)
        if m:
            with LOCK:
                r = CON.execute("SELECT pdf_path FROM maps WHERE file_token=?", (m.group(1),)).fetchone()
            if not r or not os.path.exists(r["pdf_path"]):
                return self.reply(404, {"error": "not found"})
            return self.reply(200, raw=open(r["pdf_path"], "rb").read(), ctype="application/pdf")
        if not p.startswith("/admin/"):
            return self.reply(404, {"error": "not found"})
        if not self.admin_ok():
            return self.reply(401, {"error": "unauthorized"})
        with LOCK:
            if p == "/admin/queue":
                return self.reply(200, core.queue_view(CFG, CON))
            m = re.fullmatch(r"/admin/request/(\d+)", p)
            if m:
                v = core.request_view(CFG, CON, int(m.group(1)))
                return self.reply(200 if v else 404, v or {"error": "not found"})
            if p == "/admin/report/daily":
                return self.reply(200, core.daily_summary(CON))
            if p == "/admin/report/weekly":
                return self.reply(200, core.weekly_report(CON))
            if p == "/admin/report/pool":
                return self.reply(200, core.pool_report(CON))
            if p == "/admin/alerts":
                return self.reply(200, [dict(a) for a in CON.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT 50")])
        if p == "/admin/report/reconcile":
            with LOCK:
                return self.reply(200, reconcile())
        return self.reply(404, {"error": "not found"})

    def do_POST(self):
        p = self.path.split("?")[0]
        m = re.fullmatch(r"/hooks/map-request/([A-Za-z0-9_-]+)", p)
        if m:
            if not WEBHOOK_TOKEN or not hmac.compare_digest(m.group(1), WEBHOOK_TOKEN):
                return self.reply(404, {"error": "not found"})
            try:
                data = self.body()
            except Exception:
                return self.reply(400, {"error": "invalid JSON"})
            rows = data if isinstance(data, list) else [data]
            with LOCK:
                res = [core.ingest(CFG, CON, row, "webhook") for row in rows if isinstance(row, dict)]
            return self.reply(200, {"ok": True, "results": [{"result": r.get("result"), "status": r.get("status")} for r in res]})
        if not p.startswith("/admin/"):
            return self.reply(404, {"error": "not found"})
        if not self.admin_ok():
            return self.reply(401, {"error": "unauthorized"})
        try:
            data = self.body() or {}
        except Exception:
            return self.reply(400, {"error": "invalid JSON"})
        if p == "/admin/tick":
            return self.reply(200, tick())
        with LOCK:
            m = re.fullmatch(r"/admin/(approve|reject|requeue)/(\d+)", p)
            if m:
                rid = int(m.group(2))
                if m.group(1) == "approve":
                    res = core.approve(CFG, CON, rid, data.get("by", "Joe"))
                elif m.group(1) == "reject":
                    res = core.reject(CFG, CON, rid, data.get("by", "Joe"), data.get("reason", "no reason given"))
                else:
                    core.release_claims(CON, rid)
                    core.set_status(CON, rid, "queued", "requeued by Joe", approved_by=None)
                    res = {"ok": True}
                return self.reply(200, res)
            if p == "/admin/facilities":
                return self.reply(200, core.import_facilities(CON, data if isinstance(data, list) else data.get("facilities", [])))
            if p == "/admin/suppress":
                CON.execute("INSERT OR REPLACE INTO suppression VALUES(?,?,?,?)",
                            (data["kind"], str(data["value"]).lower().strip(), data.get("reason", ""), core.iso(core.now())))
                CON.commit()
                return self.reply(200, {"ok": True})
            if p == "/admin/contacted":
                for fid in data.get("facility_ids", []):
                    CON.execute("UPDATE facilities SET last_contacted_at=? WHERE id=?", (core.iso(core.now()), fid))
                CON.commit()
                return self.reply(200, {"ok": True})
        return self.reply(404, {"error": "not found"})


def main():
    if core.env("RUN_SCHEDULER", "true").lower() == "true":
        threading.Thread(target=scheduler, daemon=True).start()
    port = int(core.env("PORT", "8080"))
    print(f"map fulfillment on :{port} mode={CFG.mode} send_enabled={CFG.send_enabled}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
