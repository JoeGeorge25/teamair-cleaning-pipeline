"""Outside services: GHL (intake backup, approvals, tasks), MailVeri (address checks), email (SMTP or GHL).

Every send goes through send_queued(), which enforces, in order:
  1. SEND_ENABLED must be true (off by default; Joe switches it on),
  2. a sender is configured (SENDER_MAILBOX + EMAIL_TRANSPORT),
  3. the requester's address passed MailVeri (VALID or ROLE_ACCOUNT),
  4. in test mode (default) the message goes only to TEST_RECIPIENT, never to the requester.
"""
import html as _html
import json
import mimetypes
import os
import smtplib
import ssl
import urllib.parse
import urllib.request
from email.message import EmailMessage

import core

UA = "teamair-map-fulfillment/1.0"


def _http(method, url, headers=None, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, method=method, data=data,
                                 headers={"User-Agent": UA, "Accept": "application/json",
                                          **({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}

# ---------------------------------------------------------------- GHL

class GHL:
    BASE = "https://services.leadconnectorhq.com"

    def __init__(self):
        self.token = core.env("GHL_TOKEN")
        self.location = core.env("GHL_LOCATION_ID")
        self.enabled = bool(self.token and self.location)

    def call(self, method, path, body=None, params=None):
        url = self.BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
        return _http(method, url, {"Authorization": f"Bearer {self.token}", "Version": "2021-07-28"}, body)

    def field_keys(self):
        r = self.call("GET", f"/locations/{self.location}/customFields")
        return {f["id"]: f["fieldKey"].split(".", 1)[1] for f in r.get("customFields", [])}

    def new_map_requests(self):
        """Contacts tagged map-request (created by a GHL Inbound Webhook workflow) not yet ingested."""
        keys, out, page = self.field_keys(), [], 1
        while True:
            r = self.call("POST", "/contacts/search", {"locationId": self.location, "page": page, "pageLimit": 100,
                          "filters": [{"field": "tags", "operator": "contains", "value": ["map-request"]}]})
            cs = r.get("contacts", [])
            for c in cs:
                if "map-request-ingested" in (c.get("tags") or []):
                    continue
                cf = {keys.get(f.get("id")): f.get("value") for f in c.get("customFields", []) if keys.get(f.get("id"))}
                out.append((c["id"], {
                    "id": cf.get("map_submission_id") or f"ghl-{c['id']}", "created_at": cf.get("map_submitted_at") or c.get("dateAdded"),
                    "first_name": c.get("firstName"), "work_email": c.get("email"), "company_name": c.get("companyName"),
                    "company_website": cf.get("map_website") or c.get("website"), "city": cf.get("map_city") or c.get("city"),
                    "service_area": cf.get("map_service_area"), "consent_to_contact": cf.get("map_consent")}))
            if len(cs) < 100:
                return out
            page += 1

    def count_map_requests(self):
        r = self.call("POST", "/contacts/search", {"locationId": self.location, "page": 1, "pageLimit": 1,
                      "filters": [{"field": "tags", "operator": "contains", "value": ["map-request"]}]})
        return r.get("total")

    def tag(self, contact_id, tags):
        self.call("POST", f"/contacts/{contact_id}/tags", {"tags": tags})

    def approvals(self):
        """Contacts Joe tagged map-approved in GHL (an alternative to approving in chat)."""
        r = self.call("POST", "/contacts/search", {"locationId": self.location, "page": 1, "pageLimit": 100,
                      "filters": [{"field": "tags", "operator": "contains", "value": ["map-approved"]}]})
        return [c["id"] for c in r.get("contacts", [])]

    def upsert(self, email, first_name=None, tags=None):
        r = self.call("POST", "/contacts/upsert", {"locationId": self.location, "email": email,
                                                    **({"firstName": first_name} if first_name else {}),
                                                    **({"tags": tags} if tags else {})})
        return r["contact"]["id"]

    def task(self, contact_id, title, body):
        due = core.iso(core.now())
        self.call("POST", f"/contacts/{contact_id}/tasks", {"title": title[:120], "body": body, "dueDate": due, "completed": False})

    def send_email(self, contact_id, sender, subject, text, attachment_url=None):
        html = "<br>".join(_html.escape(x) for x in text.split("\n"))
        body = {"type": "Email", "contactId": contact_id, "subject": subject, "html": html, "emailFrom": sender}
        if attachment_url:
            body["attachments"] = [attachment_url]
        r = self.call("POST", "/conversations/messages", body)
        return r.get("emailMessageId") or r.get("messageId") or r.get("id")

# ---------------------------------------------------------------- MailVeri

class MailVeri:
    def __init__(self):
        self.key = core.env("MAILVERI_API_KEY")
        self.url = core.env("MAILVERI_API_URL", "https://api.mailveri.com/v1/verify")   # confirm against MailVeri's docs
        self.enabled = bool(self.key)

    def verify(self, email):
        r = _http("GET", self.url + "?" + urllib.parse.urlencode({"email": email}), {"X-API-Key": self.key})
        status = r.get("status") or r.get("result") or (r.get("data") or {}).get("status") or "UNKNOWN"
        return str(status).upper().replace(" ", "_").replace("-", "_")

# ---------------------------------------------------------------- email transports

class SMTP:
    """Generic SMTP: works with the mailbox Joe chooses (Zoho, Google Workspace, Microsoft 365)."""
    def __init__(self):
        self.host = core.env("SMTP_HOST")
        self.port = int(core.env("SMTP_PORT", "465"))
        self.user = core.env("SMTP_USER")
        self.password = core.env("SMTP_PASSWORD")
        self.enabled = bool(self.host and self.user and self.password)

    def send(self, sender, to, subject, text, attachment_path=None):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = sender, to, subject
        msg.set_content(text)
        if attachment_path:
            ctype = mimetypes.guess_type(attachment_path)[0] or "application/pdf"
            main, sub = ctype.split("/", 1)
            with open(attachment_path, "rb") as fh:
                msg.add_attachment(fh.read(), maintype=main, subtype=sub, filename=os.path.basename(attachment_path))
        ctx = ssl.create_default_context()
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, context=ctx, timeout=30) as s:
                s.login(self.user, self.password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=30) as s:
                s.starttls(context=ctx)
                s.login(self.user, self.password)
                s.send_message(msg)
        return msg["Message-ID"] or f"smtp-{core.now().timestamp():.0f}"


def transport():
    kind = core.env("EMAIL_TRANSPORT", "none").lower()
    if kind == "smtp":
        t = SMTP()
        return ("smtp", t) if t.enabled else ("none", None)
    if kind == "ghl":
        t = GHL()
        return ("ghl", t) if t.enabled else ("none", None)
    return ("none", None)


def send_queued(cfg, con, mailveri=None, mailer=None):
    """Try every queued email. Returns a list of {email_id, state}. Holds everything that is not allowed yet."""
    mailveri = mailveri if mailveri is not None else MailVeri()
    kind, t = mailer if mailer is not None else transport()
    out = []
    for e in con.execute("SELECT * FROM emails WHERE state IN ('queued','held') ORDER BY id").fetchall():
        r = con.execute("SELECT * FROM map_requests WHERE id=?", (e["request_id"],)).fetchone()
        reason = None
        if not cfg.send_enabled:
            reason = "sending switched off (SEND_ENABLED)"
        elif not cfg.sender_mailbox or not t:
            reason = "no sending mailbox configured"
        elif cfg.mode == "live" and core.is_suppressed(con, r["email"]):
            reason = "requester is suppressed"
        if reason is None and r["email_check"] in ("unchecked", "UNKNOWN", "ERROR"):
            if not mailveri.enabled:
                reason = "MailVeri not configured"
            else:
                try:
                    st = mailveri.verify(r["email"])
                except Exception as exc:
                    core.log_error(cfg, r["id"], "mailveri", exc)
                    st = "ERROR"
                con.execute("UPDATE map_requests SET email_check=? WHERE id=?", (st, r["id"]))
                con.commit()
                core.note(con, r["id"], f"MailVeri: {st}")
                r = con.execute("SELECT * FROM map_requests WHERE id=?", (r["id"],)).fetchone()
        if reason is None and r["email_check"] not in core.SENDABLE:
            reason = f"address check {r['email_check']}"
            if r["email_check"] in ("INVALID", "CATCH_ALL", "DISPOSABLE", "SPAMTRAP"):
                con.execute("UPDATE emails SET state='blocked', error=? WHERE id=?", (reason, e["id"]))
                con.execute("UPDATE map_requests SET last_error=? WHERE id=?", (reason, r["id"]))
                con.commit()
                out.append({"email_id": e["id"], "state": "blocked", "reason": reason})
                continue
        if reason:
            if e["state"] != "held" or e["error"] != reason:
                con.execute("UPDATE emails SET state='held', error=? WHERE id=?", (reason, e["id"]))
                con.commit()
            out.append({"email_id": e["id"], "state": "held", "reason": reason})
            continue
        to = cfg.recipient(r["email"])                      # test mode: Joe's inbox only
        try:
            m = con.execute("SELECT pdf_path FROM maps WHERE id=?", (r["map_id"],)).fetchone() if e["kind"] == "map" else None
            if kind == "smtp":
                mid = t.send(cfg.sender_mailbox, to, e["subject"], e["body"], m["pdf_path"] if m else None)
            else:
                cid = t.upsert(to, tags=["map-test-inbox"] if cfg.mode != "live" else ["map-request"])
                mid = t.send_email(cid, cfg.sender_mailbox, e["subject"], e["body"], e["attachment_url"])
        except Exception as exc:
            core.log_error(cfg, r["id"], f"send-{e['kind']}", exc)
            con.execute("UPDATE emails SET state='held', error=? WHERE id=?", ("send error, will retry", e["id"]))
            con.execute("UPDATE map_requests SET last_error=? WHERE id=?", (f"{e['kind']} email send error", r["id"]))
            con.commit()
            out.append({"email_id": e["id"], "state": "error"})
            continue
        ts = core.iso(core.now())
        con.execute("UPDATE emails SET state='sent', to_addr=?, message_id=?, sent_at=?, error=NULL WHERE id=?",
                    (to, str(mid), ts, e["id"]))
        con.commit()
        core.note(con, r["id"], f"{e['kind']} email sent ({'test inbox' if cfg.mode != 'live' else 'requester'}), "
                                f"message id {mid}")
        if e["kind"] == "map":
            core.set_status(con, r["id"], "sent", "map email sent", sent_at=ts, last_error=None)
        out.append({"email_id": e["id"], "state": "sent", "to": "test inbox" if cfg.mode != "live" else "requester"})
    return out


def deliver_alerts(cfg, con, ghl=None, mailer=None):
    """Alerts go to Joe: as a GHL task when GHL is connected, and by email when sending is on."""
    ghl = ghl if ghl is not None else GHL()
    kind, t = mailer if mailer is not None else transport()
    done = []
    for a in con.execute("SELECT * FROM alerts WHERE delivered IS NULL ORDER BY id").fetchall():
        ways = []
        if ghl.enabled and core.flag("GHL_ALERT_TASKS", "true"):
            try:
                cid = ghl.upsert(cfg.alert_email, tags=["map-alerts"])
                ghl.task(cid, a["text"], a["text"])
                ways.append("ghl-task")
            except Exception as exc:
                core.log_error(cfg, a["request_id"], "alert-task", exc)
        if cfg.send_enabled and t and cfg.sender_mailbox:
            try:
                if kind == "smtp":
                    t.send(cfg.sender_mailbox, cfg.alert_email, f"[Map alert] {a['text'][:80]}", a["text"])
                else:
                    cid = t.upsert(cfg.alert_email, tags=["map-alerts"])
                    t.send_email(cid, cfg.sender_mailbox, f"[Map alert] {a['text'][:80]}", a["text"])
                ways.append("email")
            except Exception as exc:
                core.log_error(cfg, a["request_id"], "alert-email", exc)
        con.execute("UPDATE alerts SET delivered=? WHERE id=?", (",".join(ways) or "log only", a["id"]))
        done.append({"alert": a["id"], "via": ways or ["log only"]})
    con.commit()
    return done
