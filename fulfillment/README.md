# Dallas Contract Map fulfillment

Takes each Buildy `MapRequest`, builds a 25-facility map with a sample bid, checks it, waits for Joe's yes, then emails it.
**Test mode is the default:** every email goes to `TEST_RECIPIENT` (joeygeorge500@gmail.com), never to the requester.

## Flow

```
Buildy form ──POST──> /hooks/map-request/<WEBHOOK_TOKEN>      (backup: GHL contacts tagged map-request, every 15 min)
   received ─> queued ─> building ─> ready ──(Joe says yes)──> sent
                  │            └──> needs_review (QA failed, bid not confirmed, rejected)
                  └──> needs_info (no website / service area unclear)      failed (no consent, bad email, suppressed)
```

- **Due time:** received + 2 business days (Mon–Fri, US federal holidays skipped, America/Chicago). Weekend/holiday arrivals start at 8:00 am next business day.
- **Dedupe:** by MapRequest `id`. The same email within 30 days updates the existing request instead of starting a new map.
- **Map:** 25 facilities from the imported pool, inside the service area, matched to the building types on the requester's website. If fewer than 25 qualify, the radius widens (+5/+10/+15 mi), then nearby building types, and the map says so. Never padded.
- **Facility rules:** one active claim per facility for 90 days (also blocks the same place listed under another id), global suppression, 30-day contact cooldown, dedupe by domain and address, 11–200 staff, no staffing/remote. Every row needs a street address and a source; the source prints on the map.
- **QA gate:** 25 rows, no duplicates, nothing claimed by another request, every row has source and role, area matches (or widening recorded), no client/results claims, bid labelled "example, not a quote", and `BID_ASSUMPTIONS_CONFIRMED=true`. Any failure → `needs_review`.
- **Approval:** every map stops at `ready`. Approve with `POST /admin/approve/<id>` (Claude does this after Joe says yes in chat) or by tagging the GHL contact `map-approved`.
- **Sending:** needs `SEND_ENABLED=true`, a `SENDER_MAILBOX` and a transport, and MailVeri `VALID`/`ROLE_ACCOUNT`. Receipt email on intake, map email on approval.
- **Alerts:** 1 business day before due and when due passes (GHL task for Joe, plus email when sending is on). Daily 8:00 am summary + reconciliation, Monday weekly report.

## Endpoints

| | |
|---|---|
| `POST /hooks/map-request/<WEBHOOK_TOKEN>` | Buildy webhook (object or list). Replies with ids only. |
| `GET /files/<token>.pdf` | A built map (unguessable link). |
| `GET /health` | Mode and send switch. |
| `GET /admin/queue`, `/admin/request/<id>` | Review: map link, QA, email draft, history. |
| `POST /admin/approve/<id>` `{"by":"Joe"}`, `/admin/reject/<id>`, `/admin/requeue/<id>` | Decisions. |
| `POST /admin/facilities` `[...]`, `/admin/suppress`, `/admin/contacted` | Pool upkeep. |
| `GET /admin/report/{daily,weekly,pool,reconcile}`, `/admin/alerts`; `POST /admin/tick` | Reports, run a cycle now. |

Admin routes need `Authorization: Bearer <ADMIN_TOKEN>`.

## Settings (Railway variables — secrets go only there)

| Variable | Default | |
|---|---|---|
| `MODE` | `test` | `live` sends to requesters. Only Joe switches this. |
| `TEST_RECIPIENT`, `ALERT_EMAIL` | joeygeorge500@gmail.com | |
| `SEND_ENABLED` | `false` | Master send switch. |
| `SENDER_MAILBOX` | *(empty)* | Not chosen yet; nothing sends while empty. |
| `EMAIL_TRANSPORT` | `none` | `smtp` (attaches PDF) or `ghl` (sends a link). |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | | secret |
| `MAILVERI_API_KEY`, `MAILVERI_API_URL` | | secret; URL unconfirmed |
| `GHL_TOKEN`, `GHL_LOCATION_ID` | | secret; enables poll, approvals, alert tasks |
| `WEBHOOK_TOKEN`, `ADMIN_TOKEN` | | secret, long random strings |
| `BID_ASSUMPTIONS_CONFIRMED` | `false` | Holds every map in review until Joe confirms the sample-bid file. |
| `AUTO_APPROVE` | `false` | Leave off until Joe says otherwise. |
| `PUBLIC_URL` | | The service's https address, for map links. |
| `DATA_DIR` | `/data` | Railway volume (SQLite + PDFs). |

## Test

`python3 tests/test_fulfillment.py` — 44 checks with synthetic `FAKE` facilities and fake MailVeri/SMTP. Nothing is contacted.
